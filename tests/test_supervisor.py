from concurrent.futures import ThreadPoolExecutor

import pytest

from app import worker
from app.services import full, task_store as tasks
from app.services.runtime import models, supervisor


def new(client, tokens, key="one", goal="近7天抖音成交、热销与库存"):
    r = client.post("/api/tasks", json={"store_id":"store_001", "goal":goal},
                    headers={**tokens["operator"], "Idempotency-Key":key})
    assert r.status_code == 202, r.text
    return r.json()["task_id"]


def test_runs_and_boundaries(full_client):
    client, tokens = full_client
    for i, (goal, count) in enumerate([("近7天成交", 1), ("近7天抖音成交、热销与库存", 4)]):
        tid = new(client, tokens, str(i), goal)
        assert worker.once(supervisor.execute)
        with full.database() as db:
            t = full.task_row(db, tid)
            runs = db.execute("SELECT * FROM runs WHERE task_id=%s", (tid,)).fetchall()
            assert t["state"] == "completed", (t["result"], runs)
            assert len(runs) == count and sum(r["parent_id"] is None for r in runs) == 1
            if count > 1:
                assert t["result"]["stock_review"]["channel"] == "抖音小店"
                assert {r["role"] for r in runs} == set(models.ACCESS)
    with pytest.raises(PermissionError):
        supervisor.delegate("product", 1, ["inventory"])
    for role, auth in tokens.items():
        status = client.get("/api/agent-settings/store_001", headers=auth).status_code
        assert status == (200 if role in ("maintainer", "admin") else 403)
        assert client.get("/api/agent-settings/store_002", headers=auth).status_code == 403


@pytest.fixture
def profiles(full_db, monkeypatch):
    monkeypatch.setenv("FULL_KEY_STUB", "fixture-only")
    monkeypatch.setattr(full_db, "demo_mode_only", False)
    monkeypatch.setattr(full_db, "full_models", {name: {
        "model": name, "base_url":"http://127.0.0.1:1", "enabled":True,
        "stores":["store_001"], "verified":list(models.REQUIRED), "credential":"FULL_KEY_STUB"
    } for name in ["deepseek", "second", "stock"]})
    return full_db.full_models


def test_binding_fallback_and_budget(full_client, profiles, monkeypatch, full_db):
    client, tokens = full_client
    tid = new(client, tokens)
    config = {"default":"deepseek", "roles":{"inventory":"stock"}, "fallback":"second","expected_version":0}
    r = client.post("/api/agent-settings/store_001", json=config,
                    headers={**tokens["maintainer"], "Idempotency-Key":"set"})
    assert r.status_code == 200
    tid2 = new(client, tokens, "two")
    with full.database() as db:
        old = tasks.claim(db)
        job = tasks.claim(db)
        assert old["task_id"] == tid and job["task_id"] == tid2
        assert not old["spec"]["binding"]["config"]["roles"]
        assert job["spec"]["binding"]["config"]["roles"] == {"inventory":"stock"}
    attempts = []
    def stub(p, start):
        attempts.append(p["model"])
        return {"error":"rate_limit"} if p["model"] != "second" else {"tokens":100}
    monkeypatch.setattr(models, "invoke", stub)
    start = {"run_id":"run"}
    with pytest.raises(models.Stop, match="rate_limit"):
        models.propose(old, "inventory", start)
    models.propose(job, "inventory", start)
    assert attempts == ["deepseek","stock","second"]
    with full.database() as db:
        usage = models.ledger(db, job)
        assert usage["models"] == 2 and usage["unknown"] == 1
        assert usage["attempts"][-1]["switch"] == "rate_limit"
        assert usage["attempts"][-1]["cost_micro"] is None
    with pytest.raises(models.Stop, match="rate_limit"):
        models.propose(job, "inventory", start, fixed=True)
    profiles["second"]["verified"] = ["stream"]
    with pytest.raises(models.Stop, match="能力"):
        models.propose(job, "inventory", start)
    assert attempts[-1] == "stock" and attempts.count("second") == 1
    monkeypatch.setattr(full_db, "full_cost_limit_micro", 10)
    with pytest.raises(models.Stop, match="费用"):
        models.propose(job, "inventory", start)
    monkeypatch.delenv("FULL_KEY_STUB")
    with pytest.raises(models.Stop, match="凭据"):
        models.propose(job, "inventory", start)
    models.reserve(job, tools=29)
    def last(_):
        try:
            models.reserve(job, tools=1)
            return 1
        except models.Stop:
            return 0
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(last, range(2))) == 1


def test_preview_is_ephemeral(monkeypatch):
    from fastapi.testclient import TestClient
    from app.config import get_settings
    from server import app
    monkeypatch.setattr(get_settings(), "environment", "production")
    with TestClient(app, client=("preview-case", 50000)) as client:
        assert client.get("/api/tasks?store_id=store_001").status_code == 403
        assert client.post("/api/tasks", json={"store_id":"store_001", "goal":"近7天成交"},
                           headers={"Idempotency-Key":"demo"}).status_code == 403
        assert client.get("/api/agent-settings/store_001").status_code == 403
        for scenario, size in [("team", 4), ("simple", 1)]:
            t = client.get("/api/task-preview/store_001?scenario="+scenario).json()
            assert t["state"] == "completed" and len(t["runs"]) == size
            assert t["usage"]["models"] == 0 and t["actions"] == []


def test_role_visibility(full_client):
    client, tokens = full_client
    tid = new(client, tokens)
    path = "/api/tasks/" + tid
    for role, headers in tokens.items():
        task = client.get(path, headers=headers).json()
        assert ("cancel" in task["actions"]) == (role in ("operator", "admin"))
        if role in ("maintainer","reviewer"):
            assert client.post(path+"/cancel", json={"expected_version":1},
                               headers={**headers,"Idempotency-Key":"deny"}).status_code == 403
    assert worker.once(supervisor.execute)
    for role, headers in tokens.items():
        task = client.get(path, headers=headers).json()
        assert task["usage"]["tools"] == 3 and len(task["runs"]) == 4
        assert "text" not in task and "spec" not in task
        assert task["state"] == "completed"
