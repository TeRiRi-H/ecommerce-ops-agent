from contextlib import closing
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import server
from app.api.rate_limit import RateLimitMiddleware
from app.config import get_settings
from app.services.accounts import connect, provision
from app.services.diagnosis import INVENTORY_SQL
from app.services.sql_guard import execute_guarded_duckdb_query

URL = "/api/plans/store_001"
REVIEWER = {"x-demo-role": "reviewer"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    # TestClient instances share the application's limiter in the pytest process.
    monkeypatch.setattr(RateLimitMiddleware, "_get_key", lambda self, scope: tmp_path.name)
    with TestClient(server.app) as c:
        yield c


def draft(client):
    rows = execute_guarded_duckdb_query(client.app_state["duck_db_conn"], INVENTORY_SQL, "store_001")["rows"]
    return {"action": "save", "version": 0, "snapshot": rows,
            "quantities": {r["商品ID"]: 10 for r in rows}}


def test_draft_return_approve_and_replay(client):
    body = draft(client)
    assert client.post(URL, json=body, headers=REVIEWER).status_code == 403
    assert client.post(URL, json={**body, "role": "reviewer"}).status_code == 422
    for invalid in [False, -1, 1.5, 1000000, 0]:
        bad = {key: invalid for key in body["quantities"]}
        assert client.post(URL, json={**body, "quantities": bad}).status_code == 422
    assert client.post(URL, json={**body, "quantities": {"unknown": 1}}).status_code == 422
    assert client.post(URL, json={**body, "snapshot": []}).status_code == 409
    first = client.post(URL, json=body).json()
    plan = first["plan"]
    assert client.post(URL, json=body).status_code == 409
    assert client.get(URL).json()["events"][0]["quantities"] == body["quantities"]
    assert client.get("/api/plans/store_002", params={"plan": plan}).status_code == 404
    send = {**body, "plan": plan, "version": 1, "action": "submit"}
    assert client.post(URL, json=send).status_code == 200
    assert client.post(URL, json=send).status_code == 409
    review = {"plan": plan, "version": 2, "action": "return"}
    assert client.post(URL, json=review, headers=REVIEWER).status_code == 422
    review["note"] = "调整首款"
    assert client.post(URL, json=review).status_code == 403
    assert client.post(URL, json=review, headers=REVIEWER).status_code == 200
    send["version"] = 3
    sku = next(iter(send["quantities"]))
    send["quantities"][sku] = 20
    assert client.post(URL, json=send).status_code == 200
    approve = {"plan": plan, "version": 4, "action": "approve"}
    assert client.post(URL, json=approve, headers=REVIEWER).status_code == 200
    assert client.post(URL, json=approve, headers=REVIEWER).status_code == 409
    assert client.post(URL, json=body).status_code == 409
    events = client.get(URL, params={"plan": plan}).json()["events"]
    assert [e["status"] for e in events] == ["approved", "pending", "returned", "pending", "draft"]
    assert events[-1]["quantities"][sku] == 10 and events[0]["quantities"][sku] == 20
    assert events[2]["note"] == "调整首款"
    assert client.get(URL).json()["events"] == []


def test_stale_inventory_requires_reconfirmation(client):
    body = draft(client)
    plan = client.post(URL, json={**body, "action": "submit"}).json()["plan"]
    db = client.app_state["duck_db_conn"]
    db.execute("UPDATE products SET stock_qty=stock_qty+1 WHERE store_id='store_001'")
    review = {"plan": plan, "version": 1, "action": "approve"}
    assert client.post(URL, json=review, headers=REVIEWER).status_code == 409
    assert client.post(URL, json={**review, "action": "return", "note": "库存变化"}, headers=REVIEWER).is_success
    assert client.post(URL, json={**body, "plan": plan, "version": 2}).status_code == 409
    assert client.post(URL, json={**draft(client), "plan": plan, "version": 2}).is_success
    assert client.post(URL, json={"plan": plan, "version": 3, "action": "cancel"}).is_success


def test_account_scope_and_session(client):
    path = get_settings().workbench_db
    provision(path, "alice", "test-account-only", "operator", ["store_002"])
    assert client.get("/api/stores", headers=REVIEWER).status_code == 401
    assert client.post("/api/session", json={"name": "alice", "password": "wrong"}).status_code == 401
    def authenticate():
        token = client.post("/api/session", json={"name": "alice", "password": "test-account-only"}).json()["token"]
        client.headers.update({"Authorization": "Bearer " + token, **REVIEWER})
    authenticate()
    data = client.get("/api/stores").json()
    assert data["user"]["role"] == "operator"
    assert [s["store_id"] for s in data["stores"]] == ["store_002"]
    assert client.get("/api/schema?store_id=store_002").status_code == 200
    assert client.get("/api/schema?store_id=store_001").status_code == 403
    assert client.get(URL).status_code == 403
    assert client.post(URL, json=draft(client)).status_code == 403
    assert client.post("/api/sql/verify", json={"sql": "SELECT 1"}).status_code == 403
    assert client.post("/api/chat/stream", json={"question": "昨天成交额"}).status_code == 403
    results = client.post("/api/eval/run").json()["results"]
    assert {r["trusted_store_id"] for r in results} == {"store_002"}
    assert client.delete("/api/session").is_success
    assert client.get("/api/stores").status_code == 401
    authenticate()
    with closing(connect(path)) as db, db:
        db.execute("UPDATE sessions SET expires=0")
    assert client.get("/api/stores").status_code == 401


def test_production_disables_demo_writes(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "production")
    assert client.get("/api/stores", headers=REVIEWER).json()["user"]["role"] == "viewer"
    assert client.post(URL, json=draft(client)).status_code == 403
    monkeypatch.setattr(get_settings(), "workbench_mode", "accounts")
    assert client.get("/api/stores").status_code == 401


def test_two_editors_one_commit(client):
    body = draft(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(lambda _: client.post(URL, json=body).status_code, range(2)))
    assert sorted(codes) == [200, 409]
    assert len(client.get(URL).json()["events"]) == 1


def test_account_separation_after_restart(client):
    path = get_settings().workbench_db
    body = draft(client)
    for name, role in (("alice", "operator"), ("bob", "operator"), ("carol", "reviewer")):
        provision(path, name, "fixture-only-123", role, ["store_001"])

    def headers(c, name):
        token = c.post("/api/session", json={"name": name, "password": "fixture-only-123"}).json()["token"]
        return {"Authorization": "Bearer " + token}

    first = client.post(URL, json=body, headers=headers(client, "alice")).json()
    with TestClient(server.app) as other:
        send = {**body, "version": 1, "plan": first["plan"], "action": "submit"}
        assert other.post(URL, json=send, headers=headers(other, "bob")).status_code == 403
        assert other.post(URL, json=send, headers=headers(other, "alice")).is_success
        approval = {"version": 2, "plan": first["plan"], "action": "approve"}
        assert other.post(URL, json=approval, headers=headers(other, "carol")).is_success
        events = other.get(URL, params={"plan": first["plan"]}, headers=headers(other, "alice")).json()["events"]
        assert [e["actor"] for e in events] == ["carol", "alice", "alice"]
