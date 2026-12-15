"""Frozen business questions and independent order-level reference checks."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from time import perf_counter

from app.services.dialogue import Context
from app.services.ecommerce_seed import init_ecommerce_sandbox
from app.services.tool_agent import run_tools

SNAPSHOT = date(2026, 12, 13)


@dataclass(frozen=True)
class Case:
    question: str
    tools: tuple[str, ...]
    sid: str = "store_001"
    days: int = 7
    channel: str = "全店"
    yesterday: bool = False
    # A prior turn is supplied as structured state; no reference answer is sent.
    prior: tuple[str, str, str] | None = None
    pending: str | None = None


CASES = [
    Case("昨天店里一共收到了多少实付金额？支付了几单？", ("sales",), days=1, yesterday=True),
    Case("今天的营业额和退款金额是多少？", ("sales",), "store_002", days=1),
    Case("列出近30天各渠道成交占比。", ("channels",), "store_003", 30),
    Case("近7天抖音小店的GMV是多少？", ("sales",), channel="抖音小店"),
    Case("近7天卖得最好的商品有哪些？按销售额排。", ("products",), "store_002"),
    Case("昨天新客和复购会员各买了多少钱？", ("members",), days=1, yesterday=True),
    Case("哪些商品库存紧张，需要补货多少件？", ("inventory",), "store_003"),
    Case("帮我生成昨日的经营日报。", ("daily",), days=1, yesterday=True),
    Case("近7天GMV波动归因，按渠道拆解。", ("diagnose",)),
    Case("那天猫呢？", ("sales",), days=1, channel="天猫旗舰", yesterday=True,
         prior=("sales", "昨天", "抖音小店")),
    Case("改成近3天呢？", ("sales",), "store_002", 3, "微信小程序",
         prior=("sales", "昨天", "微信小程序")),
    Case("先查近7天热销商品，再看哪些商品需要补货。", ("products", "inventory")),
    Case("近7天抖音小店的热销商品排行", ("products",), channel="抖音小店"),
    Case("近7天微信小程序新客和复购会员各贡献多少？", ("members",), channel="微信小程序"),
    Case("查一下成交额", (), pending="period"),
    Case("那个渠道的GMV呢？", (), pending="channel"),
]


def check(conn, case, output):
    """Compare query rows, not prose, with parameterized SQL outside the production templates."""
    from datetime import timedelta

    end = SNAPSHOT - timedelta(days=int(case.yesterday))
    start = end - timedelta(days=case.days - 1)
    args = [case.sid, start, end, case.channel, case.channel]
    where = """o.store_id=? AND o.order_date BETWEEN ? AND ?
               AND (?='全店' OR o.channel=?) AND o.status='paid'"""
    name = output["name"]
    rows = output["trace"][0]["rows"]
    if not output["ok"] or not rows:
        return False
    if name == "inventory":
        expected = conn.execute("""
            SELECT p.product_id, p.safety_stock-p.stock_qty +
              CEIL(3*COALESCE((SELECT SUM(i.qty) FROM order_items i JOIN orders o USING(order_id)
                  WHERE i.product_id=p.product_id AND o.status='paid'
                  AND o.order_date BETWEEN ? AND ?),0)/7)
            FROM products p WHERE p.store_id=? AND p.stock_qty<=p.safety_stock
        """, [start, end, case.sid]).fetchall()
        return sorted((r["商品ID"], r["建议补货"]) for r in rows) == sorted(expected)
    if name == "diagnose":
        expected = conn.execute("""
            SELECT o.channel, ROUND(SUM(CASE WHEN o.order_date>=? THEN o.total_amount ELSE -o.total_amount END),2)
            FROM orders o WHERE o.store_id=? AND o.order_date BETWEEN ? AND ? AND o.status='paid' GROUP BY o.channel
        """, [start, case.sid, start - timedelta(days=7), end]).fetchall()
        channels = output["trace"][1]["rows"]
        return sorted((r["渠道"], r["变化"]) for r in channels) == sorted(expected)
    if name == "products":
        expected = conn.execute(f"""
            SELECT p.product_id, ROUND(SUM(i.line_amount),2)
            FROM orders o JOIN order_items i USING(order_id) JOIN products p USING(product_id)
            WHERE {where} AND p.store_id=o.store_id AND i.store_id=o.store_id
            GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10
        """, args).fetchall()
        return [(r.get("商品ID"), r["累计销售额"]) for r in rows] == expected
    if name in ("members", "channels"):
        key, field = ("会员分层", "buyer_tier") if name == "members" else ("渠道", "channel")
        expected = conn.execute(f"""
            SELECT o.{field}, ROUND(SUM(o.total_amount),2) FROM orders o WHERE {where} GROUP BY 1
        """, args).fetchall()
        total = sum(amount for _, amount in expected)
        return sorted((r[key], r["实付GMV"]) for r in rows) == sorted(expected) and (
            name != "channels" or all(abs(r["占比百分比"] - r["实付GMV"] * 100 / total) <= .0051 for r in rows)
        )
    amount, count = conn.execute(f"SELECT ROUND(SUM(total_amount),2), COUNT(*) FROM orders o WHERE {where}", args).fetchone()
    if name == "daily":
        return rows[0]["日期"] == end.isoformat() and rows[0]["GMV"] == amount and rows[0]["支付单数"] == count
    if name == "sales":
        a, n = ("总GMV", "总支付单数") if case.channel == "全店" else ("实付GMV", "支付单数")
        refund = conn.execute(f"SELECT ROUND(COALESCE(SUM(total_amount),0),2) FROM orders o WHERE {where.replace('paid', 'refunded')}", args).fetchone()[0]
        return (rows[0][a], rows[0][n], rows[0].get("总退款额", rows[0].get("退款额"))) == (amount, count, refund)
    return False


def _check_intersection(conn, case, results, complete):
    # 生产榜单已由 check 单独核对，这里用独立的全量预警集合重算交集。
    ranked = next(r for r in results if r["name"] == "products")["trace"][0]["rows"]
    alerts = {r[0] for r in conn.execute("""
        SELECT product_id FROM products WHERE store_id=? AND stock_qty<=safety_stock
    """, [case.sid]).fetchall()}
    expected = [r["商品ID"] for r in ranked if r["商品ID"] in alerts]
    review = complete.get("stock_review", {})
    return (review.get("matched_ids") == expected and review.get("store_id") == case.sid
            and review.get("status") == ("matched" if expected else "empty"))


async def evaluate_case(conn, case, cfg):
    prior = None
    if case.prior:
        topic, period, channel = case.prior
        prior = Context(store_id=case.sid, topic=topic, period=period, channel=channel)
    start = perf_counter()
    events = [item async for item in run_tools(conn, case.question, case.sid, prior, cfg)]
    elapsed = round((perf_counter() - start) * 1000)
    results = [data for event, data in events if event == "tool_result"]
    errors = [data["reason"] for event, data in events if event == "tool_error"]
    usage = [data["tokens"] for event, data in events if event == "model_usage"]
    complete = dict(events)["complete"]
    names = [r["name"] for r in results]
    if case.pending:
        ok = complete["status"] == "clarify" and complete["context"]["pending"] == case.pending and not results
        failure = "" if ok else "clarification"
    else:
        failure = ""
        if complete["status"] != "success":
            failure = complete["status"]
        elif sorted(names) != sorted(case.tools):
            failure = "routing"
        elif not all(check(conn, case, result) for result in results):
            failure = "numbers"
        elif {"inventory", "products"} <= set(names) and not _check_intersection(conn, case, results, complete):
            failure = "intersection"
        ok = not failure
    return {
        "question": case.question, "store_id": case.sid, "prior": case.prior,
        "expected": list(case.tools), "clarify": case.pending, "actual": names,
        "arguments": [r["args"] for r in results],
        "first_pass": ok and not errors, "final_pass": ok, "failure": failure, "errors": errors,
        "elapsed_ms": elapsed, "model_calls": len(usage),
        "tokens": sum(usage) if all(n is not None for n in usage) else None,
    }


async def evaluate(cfg, limit=None, progress=None):
    cases = CASES[:limit]
    results = []
    with init_ecommerce_sandbox(":memory:", as_of=SNAPSHOT) as conn:
        for case in cases:
            item = await evaluate_case(conn, case, cfg)
            results.append(item)
            if progress:
                progress(item)
            if len(results) >= 2 and all(r["failure"] == "error" and not r["model_calls"] for r in results[-2:]):
                break
    measured = [r for r in results if not r["clarify"]]
    delays = sorted(r["elapsed_ms"] for r in measured)
    return {
        "snapshot": SNAPSHOT.isoformat(), "mode": "model" if cfg.get("api_key") else "rules",
        "model": cfg.get("model") if cfg.get("api_key") else None, "planned": len(cases),
        "scored": len(measured), "first_pass": sum(r["first_pass"] for r in measured),
        "final_pass": sum(r["final_pass"] for r in measured),
        "recovered": sum(r["final_pass"] and not r["first_pass"] for r in measured),
        "clarifications": sum(r["final_pass"] for r in results if r["clarify"]),
        "clarification_total": len(results)-len(measured), "model_calls": sum(r["model_calls"] for r in measured),
        "tokens": sum(r["tokens"] for r in measured) if all(r["tokens"] is not None for r in measured) else None,
        "p95_ms": delays[(len(delays)*95+99)//100-1] if delays else None, "results": results,
    }
