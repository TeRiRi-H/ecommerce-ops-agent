import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from fastapi.testclient import TestClient

import server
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
