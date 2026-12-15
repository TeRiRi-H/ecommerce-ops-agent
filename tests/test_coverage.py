import asyncio
from datetime import timedelta

import pytest

from app.services.agent_eval import Case, SNAPSHOT, check
from app.services.diagnosis import compare_periods, reconcile
from app.services.ecommerce_seed import init_ecommerce_sandbox
from app.services.tool_agent import execute_tool
from app.services import tool_agent


@pytest.fixture(scope="module")
def db():
    with init_ecommerce_sandbox(":memory:", as_of=SNAPSHOT) as conn:
        conn.execute("DELETE FROM order_items")
        conn.execute("DELETE FROM products")
        conn.execute("DELETE FROM orders")
        conn.execute("""
            INSERT INTO products
            SELECT 'X' || lpad(i::VARCHAR, 3, '0'), 'store_001', '同名', '同类',
                   10, 5, 1, CASE WHEN i<=100 THEN 100 WHEN i=103 THEN 2 ELSE 0 END
            FROM range(1,112) t(i)
        """)
        conn.execute("INSERT INTO orders VALUES ('O','store_001',?,'抖音小店','paid',110,'新客')", [SNAPSHOT])
        conn.execute("""
            INSERT INTO order_items SELECT 'I'||product_id, 'O', store_id, product_id, 1, 10
            FROM products WHERE product_id >= 'X101'
        """)
        yield conn


def test_same_name_distinct_ids(db):
    ranked = execute_tool(db, "store_001", "products", {"period": "近7天", "channel": "抖音小店"})
    assert [r.get("商品ID") for r in ranked["trace"][0]["rows"]] == [f"X{i}" for i in range(101, 111)]
    case = Case("热销", ("products",), channel="抖音小店")
    assert check(db, case, ranked)
    ranked["trace"][0]["rows"].reverse()
    assert not check(db, case, ranked)


def test_coverage_outside_first_page(db):
    from app.services.planning.coverage import verify_stock

    products = execute_tool(db, "store_001", "products", {"period": "近7天"})
    inventory = execute_tool(db, "store_001", "inventory", {})
    outputs = [products, inventory]
    assert len(inventory["trace"][0]["rows"]) == 100
    report = verify_stock(db, "store_001", outputs)
    assert report["matched_ids"] == ["X103"]
    assert report["as_of"] == SNAPSHOT.isoformat()
    assert verify_stock(db, "store_002", outputs)["status"] == "incomplete"
    assert verify_stock(db, "store_001", [products])["status"] == "incomplete"
    rows = products["trace"][0]["rows"]
    rows.pop(2)
    assert verify_stock(db, "store_001", outputs)["status"] == "empty"
    del rows[0]["商品ID"]
    assert verify_stock(db, "store_001", outputs)["status"] == "incomplete"


def test_period_and_reconciliation():
    rows = [{"日期": (SNAPSHOT - timedelta(days=i)).isoformat(), "GMV": 20 if i < 7 else 10}
            for i in range(14)]
    period = compare_periods(rows)
    assert period["delta"] == 70
    wrong = [{"渠道": "抖音小店", "本期": 139, "上期": 70}]
    assert "不一致" in reconcile(period, wrong, wrong)
    rows[5]["日期"] = rows[4]["日期"]
    assert "缺日" in compare_periods(rows)["issue"]


def test_increase_corrects_decline_and_missing_day_blocks_review(db):
    async def ask():
        return [item async for item in tool_agent.run_tools(
            db, "近7天 GMV 为什么下降？", "store_001", None, {}
        )]

    db.execute("BEGIN TRANSACTION")
    try:
        db.execute("UPDATE daily_metrics SET gmv=CASE WHEN metric_date=? THEN 110 ELSE 0 END", [SNAPSHOT])
        events = asyncio.run(ask())
        text = "".join(d["delta"] for e, d in events if e == "answer_delta")
        assert "增长" in text and "+110.00" in text
        db.execute("DELETE FROM daily_metrics WHERE metric_date=?", [SNAPSHOT - timedelta(days=2)])
        assert dict(asyncio.run(ask()))["complete"]["status"] == "partial"
        assert "缺日" in dict(investigate(db))["complete"]["stop_reason"]
    finally:
        db.execute("ROLLBACK")


def investigate(db):
    async def collect():
        events = tool_agent.run_tools(db, "近7天抖音热销商品中哪些需要补货", "store_001", None, {})
        return [item async for item in events]
    return asyncio.run(collect())


def test_compound_result(db):
    events = investigate(db)
    result = dict(events)["complete"]
    assert result["status"] == "success" and result["runtime_mode"] == "demo"
    assert result["stock_review"]["matched_ids"] == ["X103"]
    assert result["stock_review"]["channel"] == "抖音小店"
    assert result["context"]["topic"] == "products"
    text = "".join(d["delta"] for e, d in events if e == "answer_delta")
    assert "X103" in text and "合计建议" not in text


def test_inventory_timeout_is_not_empty(db, monkeypatch):
    execute = tool_agent.execute_tool

    def timeout(conn, sid, name, args):
        if name == "inventory":
            return {"name": name, "store_id": sid, "args": args, "ok": False, "answer": "超时",
                    "trace": [{"error": "QUERY_TIMEOUT", "rows": []}]}
        return execute(conn, sid, name, args)

    monkeypatch.setattr(tool_agent, "execute_tool", timeout)
    result = dict(investigate(db))["complete"]
    assert result["status"] == "partial"
    assert result["stock_review"]["status"] == "incomplete"
    assert "超时" in result["stop_reason"]
