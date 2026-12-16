from concurrent.futures import ThreadPoolExecutor
from app.services import full
from app.services.diagnosis import INVENTORY_SQL
from app.services.sql_guard import execute_guarded_duckdb_query
from app.services.planning.ledger import import_legacy


def test_plan_workflow(full_client):
    c,h = full_client
    rows = execute_guarded_duckdb_query(c.app_state["duck_db_conn"], INVENTORY_SQL,"store_001")["rows"]
    url = "/api/plans/store_001"
    body = {"snapshot":rows,"quantities":{r["商品ID"]:10 for r in rows}}
    def send(action,version,plan="",actor="operator"):
        return c.post(url, headers=h[actor],json={"action":action,"version":version,"plan":plan,
            "note":"核对数量", **(body if action in ("save","submit") else {})})
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _:send("save",0),range(2)))
    assert sorted(r.status_code for r in results)==[200,409]
    plan = next(r.json()["plan"] for r in results if r.status_code==200)
    assert send("submit",1,plan).is_success
    assert send("return",2,plan,"reviewer").is_success
    assert send("submit",3,plan).is_success
    assert send("approve",4,plan,"reviewer").is_success
    assert send("save",0).status_code==409
    events = c.get(url+"?plan="+plan,headers=h["operator"]).json()["events"]
    assert [e["status"] for e in events]==["approved","pending","returned","pending","draft"]
    assert events[0]["actor"]=="reviewer" and events[-1]["actor"]=="operator"


def test_copy_twice(full_db,tmp_path):
    from app.services.accounts import initialize,connect
    from contextlib import closing
    p = tmp_path/"snapshot.sqlite3"
    initialize(str(p))
    with closing(connect(str(p))) as db, db:
        db.execute("""INSERT INTO plan_events VALUES(1,'accounts','store_001','sample',1,
            'draft','alex','','[{"商品ID":"P103"}]','{"P103":60}','2026-12-16T00:00:00Z')""")
    with full.database() as db:
        for _ in range(2):
            import_legacy(db,p,"store_001")
        assert db.execute("SELECT qty FROM plan_lines").fetchall()==[{"qty":60}]
        assert db.execute("SELECT count(*) AS n FROM auth_sessions").fetchone()["n"]==0
