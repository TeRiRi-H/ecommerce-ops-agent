"""Deterministic business metrics shared by the homepage, skills and offline eval."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import duckdb

from app.services.sql_guard import execute_guarded_duckdb_query

Row = dict[str, Any]
TREND_SQL = """
SELECT metric_date AS 日期, ROUND(gmv, 2) AS GMV, paid_orders AS 支付单数,
       ROUND(refund_amount, 2) AS 退款额, uv AS 访客数,
       ROUND(conversion_rate * 100, 2) AS 转化率百分比, ROUND(avg_order_value, 2) AS 客单价
FROM daily_metrics ORDER BY metric_date DESC LIMIT 14
""".strip()


def _cents(value: float) -> int:
    return int(Decimal(str(value)) * 100)


def compare_periods(rows: list[Row]) -> Row:
    if len(rows) != 14:
        return {"issue": "需要连续 14 天的经营数据，暂无法比较两个周期。"}
    end = date.fromisoformat(rows[0]["日期"])
    if any(row["日期"] != (end - timedelta(days=i)).isoformat() for i, row in enumerate(rows)):
        return {"issue": "经营数据存在缺日，已暂停环比分析。"}
    current, previous = (sum(_cents(r["GMV"]) for r in week) for week in (rows[:7], rows[7:]))
    return {
        "start": rows[6]["日期"], "end": rows[0]["日期"],
        "previous_start": rows[13]["日期"], "previous_end": rows[7]["日期"],
        "current": current / 100, "previous": previous / 100,
        "delta": (current - previous) / 100,
        "percent": round((current - previous) * 100 / previous, 2) if previous else None,
    }


def channel_sql(date_filter: str) -> str:
    return f"""
SELECT channel AS 渠道, COUNT(*) FILTER (WHERE status='paid') AS 支付单数,
       ROUND(SUM(CASE WHEN status='paid' THEN total_amount ELSE 0 END), 2) AS 实付GMV,
       ROUND(100 * 实付GMV / NULLIF(SUM(实付GMV) OVER (), 0), 2) AS 占比百分比,
       ROUND(SUM(CASE WHEN status='refunded' THEN total_amount ELSE 0 END), 2) AS 退款额
FROM orders
WHERE {date_filter}
GROUP BY channel ORDER BY 实付GMV DESC
""".strip()


def _breakdown_sql(period: Row, *, by_sku: bool) -> str:
    # Dates come exclusively from the validated series, never from the user question.
    start = f"DATE '{period['start']}'"
    value = "i.line_amount" if by_sku else "o.total_amount"
    dimensions = ", p.product_id AS 商品ID, p.sku_name AS 商品名称" if by_sku else ""
    joins = """JOIN order_items i ON i.order_id=o.order_id
JOIN products p ON p.product_id=i.product_id""" if by_sku else ""
    extra = f""", SUM(CASE WHEN o.order_date >= {start} AND o.status='paid' THEN i.qty ELSE 0 END) AS 销量,
       p.stock_qty AS 当前库存, p.safety_stock AS 安全阈值""" if by_sku else f""",
       ROUND(SUM(CASE WHEN o.order_date >= {start} AND o.status='refunded' THEN o.total_amount ELSE 0 END), 2) AS 退款额,
       COUNT(*) FILTER (WHERE o.order_date >= {start} AND o.status='paid') AS 支付单数,
       COUNT(*) FILTER (WHERE o.order_date < {start} AND o.status='paid') AS 上期单数"""
    return f"""
SELECT o.channel AS 渠道{dimensions},
       ROUND(SUM(CASE WHEN o.order_date >= {start} AND o.status='paid' THEN {value} ELSE 0 END), 2) AS 本期,
       ROUND(SUM(CASE WHEN o.order_date < {start} AND o.status='paid' THEN {value} ELSE 0 END), 2) AS 上期,
       ROUND(本期 - 上期, 2) AS 变化{extra}
FROM orders o {joins}
WHERE o.order_date BETWEEN DATE '{period['previous_start']}' AND DATE '{period['end']}'
GROUP BY ALL ORDER BY 变化 DESC, 渠道
""".strip()


INVENTORY_SQL = """
SELECT p.product_id AS 商品ID, p.sku_name AS 商品名称, p.stock_qty AS 当前库存,
       p.safety_stock AS 安全阈值, p.safety_stock - p.stock_qty AS 库存缺口,
       COALESCE(s.units, 0) AS 七日销量,
       CEIL(七日销量 * 3 / 7)::INTEGER + 库存缺口 AS 建议补货,
       ROUND(p.stock_qty * 7 / NULLIF(七日销量, 0), 1) AS 可售天数,
       (SELECT MAX(metric_date) FROM daily_metrics) AS 数据日期
FROM products p LEFT JOIN (
    SELECT i.product_id, SUM(i.qty) AS units
    FROM order_items i JOIN orders o ON o.order_id=i.order_id
    WHERE o.status='paid'
      AND o.order_date BETWEEN (SELECT MAX(metric_date) FROM daily_metrics) - 6
                           AND (SELECT MAX(metric_date) FROM daily_metrics)
    GROUP BY i.product_id
) s ON s.product_id=p.product_id
WHERE p.stock_qty <= p.safety_stock
ORDER BY 可售天数 ASC NULLS LAST, 建议补货 DESC, 商品ID
""".strip()


def reconcile(period: Row, channels: list[Row], items: list[Row]) -> str | None:
    if {c["渠道"] for c in channels} != {i["渠道"] for i in items}:
        return "渠道与商品明细范围不一致。"
    for key, total in (("本期", "current"), ("上期", "previous")):
        if sum(_cents(c[key]) for c in channels) != _cents(period[total]):
            return f"{key}渠道金额与经营大盘不一致。"
        for c in channels:
            amount = sum(_cents(i[key]) for i in items if i["渠道"] == c["渠道"])
            if amount != _cents(c[key]):
                return f"{key}{c['渠道']}的商品金额与渠道合计不一致。"
    return None


def diagnose(conn: duckdb.DuckDBPyConnection, store_id: str, rows: list[Row]) -> Row:
    period = compare_periods(rows)
    trace = []
    if "issue" in period:
        return {**period, "trace": trace}
    for name, by_sku in (("渠道成交与退款", False), ("分渠道商品成交", True)):
        sql = _breakdown_sql(period, by_sku=by_sku)
        result = execute_guarded_duckdb_query(conn, sql, store_id)
        trace.append({"name": name, **result})
        if not result["ok"]:
            return {"issue": f"{name}查询失败，无法核对贡献。", "trace": trace}
    channels, items = [step["rows"] for step in trace]
    issue = reconcile(period, channels, items)
    if issue:
        return {"issue": issue, "trace": trace}
    # Rank by contribution in the direction of the store's net movement.
    channels = sorted(channels, key=lambda c: c["变化"], reverse=period["delta"] >= 0)
    return {"period": period, "channels": channels, "items": items, "trace": trace}


def describe_change(report: Row) -> str:
    if report.get("issue"):
        return f"**暂停归因** · {report['issue']}"
    p = report["period"]
    change = f"{p['percent']:+.2f}%" if p["percent"] is not None else "上期为零，不计算增幅"
    lines = [
        f"近 7 日（{p['start']} 至 {p['end']}）实付 GMV **¥{p['current']:,.2f}**，"
        f"较前 7 日（¥{p['previous']:,.2f}）变化 **{p['delta']:+,.2f} 元**（{change}）。",
    ]
    if p["delta"]:
        lead = report["channels"][0]
        items = [i for i in report["items"] if i["渠道"] == lead["渠道"]]
        focus = (max if p["delta"] > 0 else min)(items, key=lambda i: i["变化"])
        lines.append(
            f"渠道贡献中，**{lead['渠道']}** 对全店{'增长' if p['delta'] > 0 else '下降'}影响最大"
            f"（{lead['变化']:+,.2f} 元），其中 **{focus['商品名称']}** 变化 {focus['变化']:+,.2f} 元。"
            f"该渠道本期退款 ¥{lead['退款额']:,.2f}，退款单未计入实付 GMV。"
        )
    else:
        lines.append("全店实付 GMV 持平，可查看各渠道的增减变化。")
    lines.append("> 按已支付订单拆分金额。仅凭成交和当前库存，无法认定活动或缺货造成了变化。")
    return "\n\n".join(lines)



def explain_channel(channel: Row) -> str:
    """Symmetric two-factor decomposition in cents; assign rounding residue to AOV."""
    a, b = channel["上期单数"], channel["支付单数"]
    before, after = channel["上期"], channel["本期"]
    header = (
        f"### {channel['渠道']} · 近 7 日与前 7 日比较\n\n"
        f"支付订单从 {a} 单变为 {b} 单，实付 GMV 从 ¥{before:,.2f} 变为 ¥{after:,.2f}，"
        f"变化 **{channel['变化']:+,.2f} 元**。"
    )
    if not a or not b:
        return header + "其中一期没有支付订单，缺少可比较的客单价，无法拆分量价贡献。"
    aov0, aov1 = Decimal(str(before)) / a, Decimal(str(after)) / b
    volume = round((b - a) * (aov0 + aov1) * 50)
    price = _cents(channel["变化"]) - volume
    primary = "两项影响幅度相同" if abs(volume) == abs(price) else (
        "订单量的影响更大" if abs(volume) > abs(price) else "客单价的影响更大"
    )
    return (
        f"{header}**{primary}**。\n\n"
        f"- 订单量贡献 {volume / 100:+,.2f} 元。\n"
        f"- 客单价从 ¥{aov0:,.2f} 变为 ¥{aov1:,.2f}，贡献 {price / 100:+,.2f} 元。\n\n"
        "> 按两期平均客单价乘订单量差额，余下变化归入客单价。两项合计等于该渠道实付 GMV 变化。"
    )
