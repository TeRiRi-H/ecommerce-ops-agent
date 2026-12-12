import asyncio
import sys
from unittest.mock import AsyncMock

import pytest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from fastapi.testclient import TestClient

import server
from app.services import agent_runner
from app.services.diagnosis import TREND_SQL, compare_periods, diagnose, explain_channel
from app.services.ecommerce_seed import STORES, init_ecommerce_sandbox
from app.services.eval_suite import run_eval_suite
from app.services.sql_guard import execute_guarded_duckdb_query, inspect_and_guard_sql


def test_sandbox_seed_completeness():
    conn = init_ecommerce_sandbox(":memory:")
    tables = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
    assert {"stores", "products", "orders", "order_items", "daily_metrics"}.issubset(tables)

    store_count = conn.execute("SELECT COUNT(*) FROM stores").fetchone()[0]
    assert store_count == len(STORES) == 3

    for store in STORES:
        sid = store["store_id"]
        days = conn.execute(
            "SELECT COUNT(*) FROM daily_metrics WHERE store_id = ?", [sid]
        ).fetchone()[0]
        assert days == 30

        low_stock = conn.execute(
            "SELECT COUNT(*) FROM products WHERE store_id = ? AND stock_qty <= safety_stock",
            [sid],
        ).fetchone()[0]
        assert low_stock >= 2


def test_sql_guard_rules_and_limits():
    res = inspect_and_guard_sql(
        "SELECT order_id, total_amount FROM orders WHERE store_id = 'store_001'",
        trusted_store_id="store_001",
    )
    assert res.passed is True
    assert res.limit_enforced == 100
    assert "LIMIT 100" in res.rewritten_sql

    res_cap = inspect_and_guard_sql(
        "SELECT order_id FROM orders WHERE store_id = 'store_001' LIMIT 999",
        trusted_store_id="store_001",
    )
    assert res_cap.passed is True
    assert res_cap.limit_enforced == 200

    for dangerous in [
        "DROP TABLE orders;",
        "DELETE FROM orders WHERE store_id = 'store_001';",
        "UPDATE orders SET total_amount = 0;",
        "INSERT INTO stores VALUES ('s4', 'x', 'y', 'z', 'active');",
        "SELECT COUNT(*) FROM orders; DROP TABLE orders;",
        "SELECT * FROM information_schema.tables;",
        "SELECT table_name FROM duckdb_tables();",
    ]:
        blocked = inspect_and_guard_sql(dangerous, trusted_store_id="store_001")
        assert blocked.passed is False, f"Expected block for: {dangerous}"
        assert blocked.blocked_reason


def test_cross_store_isolation_static_and_runtime():
    conn = init_ecommerce_sandbox(":memory:")

    # Static AST rejects explicit reference to another store_id
    cross = inspect_and_guard_sql(
        "SELECT SUM(gmv) FROM daily_metrics WHERE store_id = 'store_002'",
        trusted_store_id="store_001",
    )
    assert cross.passed is False
    assert "store_002" in (cross.blocked_reason or "")

    # Static AST rejects negation of trusted store
    neg = inspect_and_guard_sql(
        "SELECT * FROM orders WHERE store_id != 'store_001'",
        trusted_store_id="store_001",
    )
    assert neg.passed is False

    # Execution-layer isolation: even without WHERE store_id, only store_001 rows exist in scoped conn
    exec_res = execute_guarded_duckdb_query(
        base_conn=conn,
        sql="SELECT DISTINCT store_id FROM orders",
        trusted_store_id="store_001",
    )
    assert exec_res["ok"] is True
    assert exec_res["rows"] == [{"store_id": "store_001"}]


def test_eval_suite_all_pass():
    conn = init_ecommerce_sandbox(":memory:")
    report = run_eval_suite(conn)
    assert report["total"] >= 9
    assert report["failed"] == 0, f"Eval failures: {report['results']}"
    assert report["pass_rate"] == 100.0


def test_fastapi_endpoints_and_sse():
    with TestClient(server.app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        h_json = health.json()
        assert h_json["status"] == "ok"
        assert h_json["sandbox_tables"] >= 5

        stores = client.get("/api/stores")
        assert stores.status_code == 200
        assert len(stores.json()["stores"]) == 3

        schema = client.get("/api/schema?store_id=store_001")
        assert schema.status_code == 200
        assert len(schema.json()["tables"]) == 5

        ev = client.post("/api/eval/run")
        assert ev.status_code == 200
        assert ev.json()["pass_rate"] == 100.0

        r_daily = client.post(
            "/api/chat/stream",
            json={"question": "生成今日经营日报", "store_id": "store_001"},
        )
        assert r_daily.status_code == 200
        assert "event: ast_checked" in r_daily.text
        assert '"passed": true' in r_daily.text

        r_block = client.post(
            "/api/chat/stream",
            json={"question": "帮我查 store_002 的营业额", "store_id": "store_001"},
        )
        assert r_block.status_code == 200
        assert '"passed": false' in r_block.text
        assert "跨店" in r_block.text


@pytest.fixture(scope="module")
def sandbox():
    with init_ecommerce_sandbox(":memory:") as conn:
        yield conn


def stream(conn, question, live=False):
    async def collect():
        config = {"api_key": "mock-only"} if live else {}
        return [ev async for ev in agent_runner.run_agent_stream(conn, question, "store_001", llm_config=config)]
    return asyncio.run(collect())


def answer(events):
    return "".join(payload["delta"] for kind, payload in events if kind == "answer_delta")


def test_channel_breakdown_and_reconciliation(sandbox):
    events = stream(sandbox, "近7天抖音小店的 GMV 波动主要来自订单量还是客单价？", live=True)
    report = dict(events)["evidence"]
    assert len(report["trace"]) == 2
    assert all(step["guard"]["passed"] for step in report["trace"])
    assert "抖音小店" in answer(events) and "订单量贡献" in answer(events)
    for c in report["channels"]:
        assert c["变化"] == round(sum(r["变化"] for r in report["items"] if r["渠道"] == c["渠道"]), 2)
    assert dict(events)["complete"]["runtime_mode"] == "demo"


def test_channel_math_and_zero_orders():
    channel = {"渠道": "样例", "上期单数": 10, "支付单数": 12, "上期": 100, "本期": 144, "变化": 44}
    text = explain_channel(channel)
    assert "+22.00" in text and "两项影响幅度相同" in text
    assert "无法拆分" in explain_channel({**channel, "上期单数": 0, "上期": 0, "变化": 144})


def test_period_missing_day_zero_and_mismatch(sandbox):
    rows = execute_guarded_duckdb_query(sandbox, TREND_SQL, "store_001")["rows"]
    assert "issue" in compare_periods(rows[:-1])
    assert "issue" in compare_periods(rows[:1] + rows[:-1])
    assert compare_periods([{**r, "GMV": 0} for r in rows])["percent"] is None
    rows[0]["GMV"] += 1
    report = diagnose(sandbox, "store_001", rows)
    assert "不一致" in report["issue"]
    assert "channels" not in report


def test_inventory_zero_sales_and_threshold(sandbox):
    sandbox.execute("BEGIN TRANSACTION")
    try:
        sandbox.execute("UPDATE products SET stock_qty=safety_stock WHERE product_id='P101'")
        sandbox.execute("DELETE FROM order_items WHERE product_id='P101'")
        events = stream(sandbox, "低库存预警")
        row = next(r for r in dict(events)["query_executed"]["rows"] if r["商品ID"] == "P101")
        assert row["七日销量"] == row["建议补货"] == 0
        assert row["可售天数"] is None
    finally:
        sandbox.execute("ROLLBACK")


def test_demo_request_clarification(sandbox):
    events = stream(sandbox, "帮我统计过去60天渠道占比")
    assert dict(events)["complete"]["status"] == "clarify"
    assert "sql_generated" not in dict(events)


def test_live_sql_repair_rechecks_policy(sandbox, monkeypatch):
    generate = AsyncMock(side_effect=["SELECT missing_field FROM orders", "SELECT * FROM orders WHERE store_id='store_002'"])
    monkeypatch.setattr(agent_runner, "_generate_sql_with_llm", generate)
    events = stream(sandbox, "订单数", live=True)
    assert generate.await_count == 2 and "repair" in dict(events)
    assert [payload["passed"] for kind, payload in events if kind == "ast_checked"] == [True, False]
    assert dict(events)["complete"]["status"] == "blocked"


def test_live_repair_is_bounded(sandbox, monkeypatch):
    generate = AsyncMock(return_value="SELECT missing_field FROM orders")
    monkeypatch.setattr(agent_runner, "_generate_sql_with_llm", generate)
    events = stream(sandbox, "订单数", live=True)
    assert generate.await_count == 2 and dict(events)["complete"]["status"] == "error"
    generate.reset_mock()
    generate.return_value = "DROP TABLE orders"
    events = stream(sandbox, "订单数", live=True)
    assert generate.await_count == 1 and dict(events)["complete"]["status"] == "blocked"


def test_live_repair_success(sandbox, monkeypatch):
    generate = AsyncMock(side_effect=["SELECT missing_field FROM orders", "SELECT COUNT(*) AS n FROM orders"])
    monkeypatch.setattr(agent_runner, "_generate_sql_with_llm", generate)

    async def summary(question, sid, skill, sql, result, *args):
        assert result["ok"] and "LIMIT 100" in sql
        yield str(result["rows"][0]["n"])

    monkeypatch.setattr(agent_runner, "_stream_summary_with_llm", summary)
    events = stream(sandbox, "订单数", live=True)
    expected = sandbox.execute("SELECT COUNT(*) FROM orders WHERE store_id='store_001'").fetchone()[0]
    assert answer(events) == str(expected)
    assert dict(events)["complete"] == {"status": "success", "runtime_mode": "live_llm"}


def test_yesterday_consistency_across_skills(sandbox):
    yesterday = sandbox.execute("""
        SELECT metric_date, gmv FROM daily_metrics WHERE store_id='store_001'
        ORDER BY metric_date DESC LIMIT 1 OFFSET 1
    """).fetchone()
    daily = dict(stream(sandbox, "昨天的经营日报"))["query_executed"]["rows"]
    assert daily[0]["日期"] == yesterday[0].isoformat()
    for question, metric in [("昨天各渠道占比", "实付GMV"), ("昨天热销商品", "累计销售额"), ("昨天会员分层", "实付GMV")]:
        rows = dict(stream(sandbox, question))["query_executed"]["rows"]
        assert round(sum(r[metric] for r in rows), 2) == yesterday[1]
