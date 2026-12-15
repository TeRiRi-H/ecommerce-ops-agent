"""核验热销榜覆盖范围。预警工具的展示行数不代表全店商品数。"""
from datetime import timedelta
from typing import Any

import duckdb

Record = dict[str, Any]


def _incomplete(reason: str) -> Record:
    return {"status": "incomplete", "reason": reason}


def verify_stock(conn: duckdb.DuckDBPyConnection, store_id: str, outputs: list[Record]) -> Record:
    tools = {item["name"]: item for item in outputs}
    for name, label in (("products", "热销榜"), ("inventory", "全店库存")):
        item = tools.get(name)
        if item and any(step.get("error") == "QUERY_TIMEOUT" for step in item["trace"]):
            return _incomplete(f"{label}查询超时")
        if not item or not item["ok"] or item.get("store_id") != store_id:
            return _incomplete(f"{label}尚未核实")

    products = tools["products"]
    ranked = products["trace"][0]["rows"]
    ids = [row.get("商品ID") for row in ranked]
    if not all(ids) or len(ids) > 10 or len(set(ids)) != len(ids):
        return _incomplete("热销商品 ID 缺失、重复或榜单范围异常")
    args = products["args"]
    period = args["period"]
    days = 1 if period in ("今天", "昨天") else int(period[1:-1])
    offset = int(period == "昨天")
    try:
        dates = conn.execute("""
            SELECT DISTINCT metric_date FROM daily_metrics
            WHERE store_id = ? ORDER BY metric_date DESC LIMIT ?
        """, [store_id, days + offset]).fetchall()
        # 只查询本店榜上的十个 ID，不能拿预警列表第一页排除其他候选。
        stocks = conn.execute("""
            SELECT product_id, stock_qty, safety_stock FROM products
            WHERE store_id = ? AND product_id IN (SELECT unnest(?::VARCHAR[]))
        """, [store_id, ids]).fetchall()
    except duckdb.Error:
        return _incomplete("库存覆盖复核未完成")
    if len(dates) != days + offset or dates[-1][0] != dates[0][0] - timedelta(days=days + offset - 1):
        return _incomplete("销售窗口存在缺日")
    as_of = dates[0][0].isoformat()
    alerts = tools["inventory"]["trace"][0]["rows"]
    if any(row.get("数据日期") != as_of for row in ranked + alerts):
        return _incomplete("销售与库存快照日期不一致")
    return _match(ranked, stocks, {
        "store_id": store_id, "channel": args.get("channel", "全店"), "as_of": as_of,
        "start": dates[-1][0].isoformat(), "end": dates[offset][0].isoformat(),
    })


def _match(ranked: list[Record], stocks: list[tuple], scope: Record) -> Record:
    by_id = {sku: (stock, threshold) for sku, stock, threshold in stocks}
    items = []
    for row in ranked:
        sku = row["商品ID"]
        if sku not in by_id:
            return _incomplete(f"缺少 {sku} 的库存记录")
        stock, threshold = by_id[sku]
        if stock != row["当前库存"] or stock is None or threshold is None:
            return _incomplete(f"{sku} 库存变化或阈值缺失，请重新调查")
        items.append({"id": sku, "name": row["商品名称"], "sales": row["累计销售额"],
                      "stock": stock, "threshold": threshold, "alert": stock <= threshold})
    matched = [item["id"] for item in items if item["alert"]]
    return {**scope, "status": "matched" if matched else "empty", "items": items,
            "matched_ids": matched}


def describe_stock(report: Record) -> str:
    if report["status"] == "incomplete":
        return f"**尚无法判断缺货风险**。{report['reason']}，请补齐证据后重试。"
    scope = f"{report['channel']}（{report['start']} 至 {report['end']}）"
    count = len(report["items"])
    matches = report["matched_ids"]
    if not count:
        return f"{scope}没有已支付的热销商品记录，本次无候选款。"
    if not matches:
        return f"{scope}热销榜的 {count} 款商品均高于全店安全库存。"
    return (f"{scope}热销榜中 **{len(matches)} 款**达到或低于全店安全库存，"
            f"商品 ID 为 {'、'.join(matches)}。当前库存只能说明风险，无法证明历史销量变化的原因。")
