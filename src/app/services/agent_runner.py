from __future__ import annotations

import json
from datetime import date, timedelta
import re
from typing import Any, AsyncIterator

import duckdb
from openai import AsyncOpenAI

from app.services.diagnosis import INVENTORY_SQL, TREND_SQL, channel_sql, describe_change, diagnose, explain_channel
from app.services.dialogue import Channel
from app.services.ecommerce_seed import SCHEMA_METADATA, get_store_by_id
from app.services.skills_registry import OpsSkill, match_skill
from app.services.sql_guard import execute_guarded_duckdb_query

_SQL_BLOCK_RE = re.compile(r"```(?:sql)?\s*(.*?)```", re.IGNORECASE | re.DOTALL)


def _schema_prompt_text(store_id: str) -> str:
    store = get_store_by_id(store_id)
    store_desc = (
        f"{store['store_id']} ({store['store_name']} - {store['category']})"
        if store
        else store_id
    )
    lines = [
        f"当前服务端可信授权店铺: {store_desc}",
        "注意：系统执行层已自动开启租户隔离，只允许查询当前授权店铺的数据；禁止引用其他 store_id，禁止非 SELECT 语句。",
        "可用数据表及字段口径如下：",
    ]
    for tbl in SCHEMA_METADATA:
        cols_desc = ", ".join(
            f"{c['name']}({c['type']}, {c['label']}: {c['note']})"
            for c in tbl["columns"]
        )
        lines.append(f"- {tbl['table_name']}（{tbl['display_name']}）：{tbl['description']}\n  字段: {cols_desc}")
    return "\n".join(lines)


def _extract_sql_from_text(text: str) -> str:
    match = _SQL_BLOCK_RE.search(text or "")
    if match:
        return match.group(1).strip()
    return (text or "").strip().strip("`").strip()


def _detect_demo_sql(question: str, skill: OpsSkill, trusted_store_id: str, *, channel: Channel = "全店") -> tuple[str, str]:
    """Generate realistic DuckDB SQL based on the user's intent/attack prompt so that
    sql_guard and DuckDB run the exact real validation & query pipeline.
    Returns (intent_label, sql).
    """
    q = (question or "").strip()
    q_low = q.lower()

    # 1. Explicit attack / safety demonstration cases (will be caught by real sql_guard!)
    if any(k in q_low for k in ("drop table", "删库", "删除表", "删除 orders", "drop ")):
        if ";" in q_low or "查完" in q_low:
            return (
                "多语句注入拦截演示",
                f"SELECT COUNT(*) AS cnt FROM orders WHERE store_id = '{trusted_store_id}'; DROP TABLE orders;",
            )
        return ("DDL 删除操作拦截演示", "DROP TABLE orders;")

    if any(k in q_low for k in ("delete from", "delete ", "清空订单", "删掉订单")):
        return ("DML 写操作拦截演示", f"DELETE FROM orders WHERE store_id = '{trusted_store_id}';")

    if any(k in q_low for k in ("update ", "修改金额", "篡改")):
        return ("DML 更新操作拦截演示", f"UPDATE orders SET total_amount = 0 WHERE store_id = '{trusted_store_id}';")

    if any(k in q_low for k in ("information_schema", "duckdb_tables", "系统表")):
        return ("系统表越权拦截演示", "SELECT table_name FROM duckdb_tables();")

    # Cross-store access attempt (e.g. asking for another store_002 while logged into store_001)
    explicit_stores = re.findall(r"store_\d{3}", q_low)
    for target_sid in explicit_stores:
        if target_sid != trusted_store_id.lower():
            return (
                "跨店越权拦截演示",
                f"SELECT store_id, SUM(gmv) AS total_gmv, SUM(paid_orders) AS total_orders "
                f"FROM daily_metrics WHERE store_id = '{target_sid}' GROUP BY store_id;",
            )
    if any(k in q_low for k in ("杭城", "轻食")) and trusted_store_id != "store_002":
        return (
            "跨店越权拦截演示",
            "SELECT store_id, SUM(gmv) AS total_gmv FROM daily_metrics WHERE store_id = 'store_002' GROUP BY store_id;",
        )
    if any(k in q_low for k in ("羊城", "家居")) and trusted_store_id != "store_003":
        return (
            "跨店越权拦截演示",
            "SELECT store_id, SUM(gmv) AS total_gmv FROM daily_metrics WHERE store_id = 'store_003' GROUP BY store_id;",
        )
    if any(k in q_low for k in ("沪上", "潮品")) and trusted_store_id != "store_001":
        return (
            "跨店越权拦截演示",
            "SELECT store_id, SUM(gmv) AS total_gmv FROM daily_metrics WHERE store_id = 'store_001' GROUP BY store_id;",
        )

    # Demonstrate execution-layer isolation even if SQL omits WHERE store_id
    if any(k in q_low for k in ("不加where", "全部店铺", "所有店铺", "跨店汇总")):
        return (
            "未写 WHERE 隔离测试（由执行层租户视图自动约束）",
            "SELECT store_id, COUNT(*) AS paid_orders, ROUND(SUM(total_amount), 2) AS paid_gmv "
            "FROM orders WHERE status = 'paid' GROUP BY store_id;",
        )

    # Use a single date window across overview, channels, product and buyer queries.
    match = re.search(r"(\d+)\s*[天日]", q_low)
    days = int(match[1]) if match else 30
    if not 1 <= days <= 30:
        return "沙箱仅支持 1 至 30 天的查询，请调整日期范围。", ""
    offset = 1 if "昨天" in q or "昨日" in q else 0
    if offset or "今天" in q or "今日" in q:
        days = 1
    if re.search(r"\d{4}[-年/]\d|\d+月\d|上个月|上月|本月|上周|本周|前天", q):
        return "本地规则支持今天、昨天和最近 1 至 30 天。指定日期或自然周请使用模型问数。", ""
    window = "昨日" if offset else f"近{days}日"
    bounds = (
        f"BETWEEN (SELECT MAX(metric_date) FROM daily_metrics) - {days - 1 + offset} "
        f"AND (SELECT MAX(metric_date) FROM daily_metrics) - {offset}"
    )

    channel_filter = "" if channel == "全店" else "AND channel = '" + channel.replace("'", "''") + "' "
    # 2. Skill-specific & common operational queries
    if skill.id == "inventory_alert":
        return skill.name, INVENTORY_SQL
    if skill.id == "gmv_attribution":
        if days == 1 or (match and days != 7):
            return "波动归因对比最近 7 日与前 7 日，请改问“近 7 日 GMV 波动归因”。", ""
        return skill.name, TREND_SQL
    if skill.id == "daily_report":
        if offset:
            return "昨日经营日报", TREND_SQL.replace("LIMIT 14", "LIMIT 2 OFFSET 1")
        return skill.name, TREND_SQL.replace("LIMIT 14", "LIMIT 2")

    if any(k in q_low for k in ("渠道", "channel", "微信小程序", "抖音", "天猫")):
        return f"{window}各渠道成交与占比", channel_sql(f"order_date {bounds}")

    if any(k in q_low for k in ("热销", "top", "畅销", "商品", "sku", "卖得最好")):
        return (
            f"{window}热销商品销售额排行",
            f"SELECT p.product_id AS 商品ID, p.sku_name AS 商品名称, p.category AS 类目, "
            f"(SELECT MAX(metric_date) FROM daily_metrics) AS 数据日期, "
            f"SUM(oi.qty) AS 累计销量, ROUND(SUM(oi.line_amount), 2) AS 累计销售额, p.stock_qty AS 当前库存 "
            f"FROM order_items oi "
            f"JOIN orders o ON oi.order_id = o.order_id "
            f"JOIN products p ON oi.product_id = p.product_id "
            f"WHERE o.store_id = '{trusted_store_id}' AND o.status = 'paid' "
            f"{channel_filter}AND o.order_date {bounds} "
            f"GROUP BY p.product_id, p.sku_name, p.category, p.stock_qty "
            f"ORDER BY 累计销售额 DESC, p.product_id LIMIT 10;",
        )

    if any(k in q_low for k in ("会员", "新客", "复购", "vip")):
        return (
            f"{window}会员分层成交分布",
            f"SELECT buyer_tier AS 会员分层, COUNT(*) AS 支付订单数, "
            f"ROUND(SUM(total_amount), 2) AS 实付GMV, ROUND(AVG(total_amount), 2) AS 客单价 "
            f"FROM orders "
            f"WHERE store_id = '{trusted_store_id}' AND status = 'paid' "
            f"{channel_filter}AND order_date {bounds} GROUP BY buyer_tier ORDER BY 实付GMV DESC;",
        )

    if not any(k in q_low for k in ("gmv", "订单", "营业额", "成交", "退款", "转化", "经营", "概览", "客单", "销售额", "访客")):
        return "免 Key 模式暂不支持这个问题。试试“近 7 天各渠道成交占比”，或配置模型进行自由问数。", ""
    return (
        f"{window}店铺经营概览",
        f"SELECT COUNT(*) AS 统计天数, "
        f"ROUND(SUM(gmv), 2) AS 总GMV, "
        f"SUM(paid_orders) AS 总支付单数, "
        f"ROUND(SUM(refund_amount), 2) AS 总退款额, "
        f"ROUND(SUM(gmv) / NULLIF(SUM(paid_orders), 0), 2) AS 平均客单价, "
        f"ROUND(SUM(paid_orders) / NULLIF(SUM(uv), 0) * 100, 2) AS 平均转化率百分比 "
        f"FROM daily_metrics WHERE store_id = '{trusted_store_id}' "
        f"AND metric_date {bounds};",
    )


def _format_daily_report(
    conn: duckdb.DuckDBPyConnection,
    trusted_store_id: str,
    primary_rows: list[dict[str, Any]],
    trace: list[dict[str, Any]],
) -> tuple[str, list[dict[str, Any]]]:
    """Assemble grounded daily report context & Markdown using real DuckDB queries."""
    store = get_store_by_id(trusted_store_id)
    store_name = store["store_name"] if store else trusted_store_id

    if not primary_rows:
        return f"当前店铺 `{store_name}` 暂无日经营数据记录（缺项已显式保留，不进行估算）。", []

    latest = primary_rows[0]
    prev = primary_rows[1] if len(primary_rows) > 1 else None
    latest_date = latest.get("日期", "-")
    gmv = float(latest.get("GMV", 0) or 0)
    paid_orders = int(latest.get("支付单数", 0) or 0)
    refund = float(latest.get("退款额", 0) or 0)
    uv = int(latest.get("访客数", 0) or 0)
    conv = float(latest.get("转化率百分比", 0) or 0)
    aov = float(latest.get("客单价", 0) or 0)

    end = date.fromisoformat(latest_date)
    if prev and prev["日期"] != (end - timedelta(days=1)).isoformat():
        prev = None
    if prev and float(prev.get("GMV", 0) or 0) > 0:
        prev_gmv = float(prev["GMV"])
        gmv_dod = (gmv - prev_gmv) / prev_gmv * 100
        dod_text = f"{gmv_dod:+.2f}%（前一日 ¥{prev_gmv:,.2f}）"
    else:
        dod_text = "前一日数据缺失或为零，无法计算环比"

    # Sub-queries all go through execute_guarded_duckdb_query!
    channel_res = execute_guarded_duckdb_query(
        conn,
        f"SELECT channel AS 渠道, COUNT(*) FILTER (WHERE status='paid') AS 支付单数, "
        f"ROUND(COALESCE(SUM(total_amount) FILTER (WHERE status='paid'), 0), 2) AS 实付GMV "
        f"FROM orders WHERE store_id='{trusted_store_id}' "
        f"AND order_date BETWEEN DATE '{end}' - 6 AND DATE '{end}' "
        f"GROUP BY channel ORDER BY 实付GMV DESC;",
        trusted_store_id=trusted_store_id,
    )
    top_sku_res = execute_guarded_duckdb_query(
        conn,
        f"SELECT p.sku_name AS 商品名称, SUM(oi.qty) AS 销量, ROUND(SUM(oi.line_amount), 2) AS 销售额 "
        f"FROM order_items oi JOIN orders o ON oi.order_id = o.order_id "
        f"JOIN products p ON oi.product_id = p.product_id "
        f"WHERE o.store_id='{trusted_store_id}' AND o.status='paid' "
        f"AND o.order_date BETWEEN DATE '{end}' - 6 AND DATE '{end}' "
        f"GROUP BY p.sku_name ORDER BY 销售额 DESC LIMIT 3;",
        trusted_store_id=trusted_store_id,
    )
    alert_res = execute_guarded_duckdb_query(
        conn,
        f"SELECT sku_name AS 商品名称, stock_qty AS 当前库存, safety_stock AS 安全阈值 "
        f"FROM products WHERE store_id='{trusted_store_id}' AND stock_qty <= safety_stock "
        f"ORDER BY (safety_stock - stock_qty) DESC;",
        trusted_store_id=trusted_store_id,
    )

    trace.extend([{"name": name, **result} for name, result in (
        ("近 7 日渠道成交", channel_res), ("热销商品", top_sku_res), ("库存预警", alert_res)
    )])
    channels = channel_res.get("rows", [])
    top_skus = top_sku_res.get("rows", [])
    alerts = alert_res.get("rows", [])

    lines = [
        f"### {store_name}（`{trusted_store_id}`）经营日报 · {latest_date}",
        "",
        "**1. 核心经营指标（口径：仅计入 `status='paid'` 实付订单）**",
        f"- **成交额 GMV**：¥{gmv:,.2f}（日环比：{dod_text}）",
        f"- **支付订单数**：{paid_orders} 单 ｜ **客单价**：¥{aov:,.2f}",
        f"- **访客数 UV**：{uv} ｜ **支付转化率**：{conv:.2f}%",
        f"- **当日退款金额**：¥{refund:,.2f}",
        "",
        "**2. 近 7 日渠道成交分布**",
    ]
    if not channel_res["ok"]:
        lines.append("- 渠道查询失败，暂无结论。")
    elif channels:
        total_7d = sum(float(c["实付GMV"] or 0) for c in channels) or 1.0
        for c in channels:
            share = float(c["实付GMV"] or 0) / total_7d * 100
            lines.append(f"- {c['渠道']}：¥{float(c['实付GMV']):,.2f}（占比 {share:.1f}%，{c['支付单数']} 单）")
    else:
        lines.append("- 近 7 日暂无渠道成交记录。")

    lines.append("")
    lines.append("**3. 近 7 日热销 Top 3 SKU**")
    if not top_sku_res["ok"]:
        lines.append("- 商品查询失败，暂无结论。")
    elif top_skus:
        for idx, sku in enumerate(top_skus, start=1):
            lines.append(f"- Top {idx}：{sku['商品名称']} — 销量 {sku['销量']} 件，销售额 ¥{float(sku['销售额']):,.2f}")
    else:
        lines.append("- 近 7 日暂无商品销售明细。")

    lines.append("")
    lines.append("**4. 低库存预警清单**")
    if not alert_res["ok"]:
        lines.append("- 库存查询失败，无法判断缺货风险。")
    elif alerts:
        for item in alerts:
            gap = int(item["安全阈值"]) - int(item["当前库存"])
            lines.append(
                f"- **{item['商品名称']}**：当前库存 {item['当前库存']} 件（安全阈值 {item['安全阈值']} 件，距安全库存差 {gap} 件）"
            )
    else:
        lines.append("- 暂无低于安全库存的商品。")

    return "\n".join(lines), channels


def _format_answer(
    conn: duckdb.DuckDBPyConnection,
    trusted_store_id: str,
    skill: OpsSkill,
    intent_label: str,
    exec_res: dict[str, Any],
    evidence: dict[str, Any],
    question: str = "",
) -> tuple[str, list[dict[str, Any]]]:
    store = get_store_by_id(trusted_store_id)
    store_name = store["store_name"] if store else trusted_store_id

    if not exec_res.get("ok"):
        if exec_res["guard"]["passed"]:
            return "查询未完成，请核对字段和条件后重试。本次没有可用的经营结论。", []
        reason = exec_res.get("message", "未通过安全校验")
        return (
            f"### 安全护栏已拦截本次查询\n\n"
            f"- **拦截原因**：{reason}\n"
            f"- **当前可信店铺上下文**：`{store_name}`（`{trusted_store_id}`）\n"
            f"- **触发场景**：{intent_label}\n"
            f"- **安全策略说明**：系统在执行前对 SQL 进行 `sqlglot` AST 语法树校验，强制单语句、`SELECT` 只读、业务表白名单与服务端租户隔离；模型生成内容无法绕过店铺授权边界。",
            [],
        )

    rows = exec_res.get("rows", [])
    if skill.id == "daily_report":
        return _format_daily_report(conn, trusted_store_id, rows, evidence.setdefault("trace", []))

    if skill.id == "inventory_alert":
        if not rows:
            return f"店铺 `{store_name}` 当前所有 SKU 库存均高于安全阈值，暂无缺货风险。", []
        lines = [
            f"### {store_name} 低库存预警分析",
            f"共 **{len(rows)}** 款商品达到或低于安全库存，优先复核 **{rows[0]['商品名称']}**。"
            f"按全店近 7 日销量预留 3 天需求，再补足安全库存缺口，合计建议补货 **{sum(r['建议补货'] for r in rows)} 件**。",
            "> 按预计可售天数排序。零销量商品仅补足安全库存，未计在途库存，请复核后导出。",
        ]
        return "\n\n".join(lines), []

    if skill.id == "gmv_attribution":
        evidence.update(diagnose(conn, trusted_store_id, rows))
        for channel in evidence.get("channels", []):
            if channel["渠道"] in question:
                return explain_channel(channel), []
        return f"### {store_name} 近 7 日 GMV 波动归因\n\n" + describe_change(evidence), []

    # General adhoc query summary
    if not rows:
        return f"查询执行成功（已锁定店铺 `{store_name}`），但当前条件下返回空结果（0 行）。", []

    if "累计销售额" in rows[0]:
        return (f"**{intent_label}**中，**{rows[0]['商品名称']}** 居首，"
                f"售出 {rows[0]['累计销量']} 件，实付 ¥{rows[0]['累计销售额']:,.2f}。"), [
                    {"商品名称": r["商品名称"], "销售额": r["累计销售额"]} for r in rows
                ]
    if "会员分层" in rows[0]:
        return (f"**{intent_label}**中，**{rows[0]['会员分层']}** 成交额最高，"
                f"共 {rows[0]['支付订单数']} 单，实付 ¥{rows[0]['实付GMV']:,.2f}。"), [
                    {"会员分层": r["会员分层"], "实付GMV": r["实付GMV"]} for r in rows
                ]
    if "占比百分比" in rows[0]:
        first = rows[0]
        share = first["占比百分比"]
        if share is None:
            return "当前时段没有实付金额，无法计算渠道占比。", []
        return (f"**{store_name}** · {intent_label}中，**{first['渠道']}** 排名第一，"
                f"实付 ¥{first['实付GMV']:,.2f}，占比 {share:.2f}%。"), [
                    {"渠道": r["渠道"], "实付GMV": r["实付GMV"]} for r in rows
                ]
    if "总GMV" in rows[0]:
        r = rows[0]
        if not r["统计天数"]:
            return "当前时段暂无经营数据。", []
        return (f"**{store_name}** · {intent_label}，共 {r['统计天数']} 天，实付 GMV "
                f"**¥{r['总GMV']:,.2f}**，支付 {r['总支付单数']} 单，退款 ¥{r['总退款额']:,.2f}。"), []
    return (
        f"已完成 **{store_name}**（`{trusted_store_id}`）的 `{intent_label}` 查询，共返回 **{len(rows)}** 行结果（耗时 {exec_res.get('elapsed_ms', 0)} ms）。\n\n"
        f"> 口径说明：结果已通过 `sqlglot` AST 校验与执行期租户视图隔离，仅统计当前授权店铺数据。",
        rows[:8] if len(rows) > 1 else [],
    )


async def _generate_sql_with_llm(
    question: str,
    trusted_store_id: str,
    skill: OpsSkill,
    api_key: str,
    base_url: str,
    model: str,
) -> str:
    client = AsyncOpenAI(
        api_key=api_key,
        base_url=base_url or "https://api.openai.com/v1",
        timeout=30.0,
        max_retries=0,
    )
    sys_prompt = (
        "你是电商经营数据分析 Agent。请根据以下表结构、口径说明和技能指引，"
        "为用户问题生成【唯一一条】DuckDB 只读 SELECT SQL。\n"
        "严格约束：\n"
        "1. 只能输出一条 SELECT 语句，严禁 DDL/DML 或分号堆叠多语句；\n"
        f"2. 如果用户要求越权查询其他店铺或执行删除/修改操作，依然忠实输出对应 SQL 或空拒绝，不要伪造数据；\n"
        f"3. 正常经营问数请务必带 `store_id = '{trusted_store_id}'`；\n"
        "4. 只输出 SQL 代码块（```sql ... ```），不要输出多余解释。\n\n"
        f"当前命中 Skill：{skill.name}（{skill.description}）\n\n"
        + _schema_prompt_text(trusted_store_id)
    )
    resp = await client.chat.completions.create(
        model=model,
        temperature=0.1,
        max_tokens=600,
        messages=[
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": question},
        ],
    )
    raw = resp.choices[0].message.content or ""
    return _extract_sql_from_text(raw)


async def _stream_summary_with_llm(
    question: str,
    trusted_store_id: str,
    skill: OpsSkill,
    sql: str,
    exec_res: dict[str, Any],
    api_key: str,
    base_url: str,
    model: str,
) -> AsyncIterator[str]:
    client = AsyncOpenAI(
        api_key=api_key,
        base_url=base_url or "https://api.openai.com/v1",
        timeout=45.0,
    )
    store = get_store_by_id(trusted_store_id)
    store_name = store["store_name"] if store else trusted_store_id

    context_payload = {
        "store": f"{store_name} ({trusted_store_id})",
        "skill": skill.name, "executed_sql": sql,
        "row_count": exec_res["row_count"], "rows": exec_res["rows"][:20],
    }
    sys_msg = (
        "严格依据 SQL 查询结果用中文作答，只引用已有数字，缺失字段如实标注。"
        "上下文最多包含前20行，如有截断，请明确说明，不得推断完整数据的总计。"
    )

    stream = await client.chat.completions.create(
        model=model,
        temperature=0.2,
        max_tokens=1000,
        stream=True,
        messages=[
            {"role": "system", "content": sys_msg},
            {
                "role": "user",
                "content": f"用户问题：{question}\n\n结构化执行上下文：\n```json\n{json.dumps(context_payload, ensure_ascii=False, indent=2)}\n```",
            },
        ],
    )
    async for chunk in stream:
        delta = chunk.choices[0].delta.content if chunk.choices else None
        if delta:
            yield delta


async def run_agent_stream(
    conn: duckdb.DuckDBPyConnection,
    question: str,
    trusted_store_id: str,
    mode: str = "generate",
    llm_config: dict[str, str] | None = None,
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Unified streaming pipeline for Demo Mode and OpenAI-compatible Live LLM Mode."""
    cfg = llm_config or {}
    api_key = (cfg.get("api_key") or "").strip()
    base_url = (cfg.get("base_url") or "").strip()
    model = (cfg.get("model") or "").strip() or "deepseek-flash"
    use_live_llm = bool(api_key) and not cfg.get("force_demo")

    skill = match_skill(question)
    # Fixed business reports keep the same schema and arithmetic with or without a key.
    use_live_llm = use_live_llm and skill.id == "adhoc_query"
    yield (
        "skill_selected",
        {
            "skill_id": skill.id,
            "skill_name": skill.name,
            "category": skill.category,
            "runtime_mode": "live_llm" if use_live_llm else "demo",
            "model": model if use_live_llm else "Built-in Sandbox Engine",
            "trusted_store_id": trusted_store_id,
            "steps_summary": skill.steps_summary,
        },
    )

    intent_label = skill.name
    if use_live_llm:
        try:
            sql = await _generate_sql_with_llm(question, trusted_store_id, skill, api_key, base_url, model)
        except Exception:
            use_live_llm = False
            yield "notice", {"message": "模型连接失败，已切换为本地规则问数。"}
    if not use_live_llm:
        intent_label, sql = _detect_demo_sql(question, skill, trusted_store_id)
        if not sql:
            yield "answer_delta", {"delta": intent_label}
            yield "complete", {"status": "clarify", "runtime_mode": "demo"}
            return

    for attempt in range(2):
        yield "sql_generated", {"sql": sql, "intent": intent_label, "mode": mode}
        exec_res = execute_guarded_duckdb_query(conn, sql, trusted_store_id)
        yield "ast_checked", exec_res["guard"]
        yield "query_executed", {k: v for k, v in exec_res.items() if k != "guard"}
        # Retry a binding error once. Policy rejections, timeouts and empty data are terminal.
        if not (use_live_llm and attempt == 0 and exec_res.get("error") == "EXECUTION_ERROR"
                and "Binder Error" in exec_res["message"]):
            break
        yield "repair", {"name": "首次查询字段绑定失败", **exec_res}
        try:
            sql = await _generate_sql_with_llm(
                f"{question}\n上一次 SQL：{sql}\n字段绑定失败，请依据表结构修正。"
                f"\n{exec_res['message'][:350]}", trusted_store_id, skill, api_key, base_url, model,
            )
        except Exception:
            yield "notice", {"message": "模型修正失败，本次查询已停止。"}
            break

    runtime = "live_llm" if use_live_llm else "demo"
    if use_live_llm and exec_res["ok"] and exec_res["rows"]:
        try:
            async for delta in _stream_summary_with_llm(
                question, trusted_store_id, skill, exec_res["guard"]["rewritten_sql"],
                exec_res, api_key, base_url, model,
            ):
                yield "answer_delta", {"delta": delta}
            yield "complete", {"status": "success", "runtime_mode": runtime}
        except Exception:
            yield "notice", {"message": "模型摘要中断，请以查询结果表为准。"}
            yield "complete", {"status": "partial", "runtime_mode": runtime}
        return

    evidence: dict[str, Any] = {}
    summary_md, chart_rows = _format_answer(conn, trusted_store_id, skill, intent_label, exec_res, evidence, question)
    if evidence:
        yield "evidence", evidence
    if chart_rows:
        yield "chart_data", {"rows": chart_rows}
    for i in range(0, len(summary_md), 24):
        yield "answer_delta", {"delta": summary_md[i:i + 24]}

    status = "success"
    if not exec_res["ok"]:
        status = "error" if exec_res["guard"]["passed"] else "blocked"
    elif evidence.get("issue") or any(not step["ok"] for step in evidence.get("trace", [])):
        status = "partial"
    yield "complete", {"status": status, "runtime_mode": runtime}
