from datetime import timedelta

import pytest

from app.services.agent_eval import Case, SNAPSHOT, check
from app.services.diagnosis import compare_periods, reconcile
from app.services.ecommerce_seed import init_ecommerce_sandbox
from app.services.tool_agent import execute_tool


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
