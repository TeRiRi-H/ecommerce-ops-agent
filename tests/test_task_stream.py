import pytest
from app import worker
from app.services import full, task_store as tasks


def submit(client, tokens, key="one", goal="近7天热销商品库存"):
    return client.post("/api/tasks", json={"store_id": "store_001", "goal": goal},
                       headers={**tokens["operator"], "Idempotency-Key": key})


def test_stream_replay_conflict_cancel(full_client):
    client, tokens = full_client
    result = submit(client, tokens)
    assert result.status_code == 202
    assert submit(client, tokens).json() == result.json()
    assert submit(client, tokens, goal="GMV").status_code == 409
    tid = result.json()["task_id"]
    path = "/api/tasks/" + tid
    headers = {**tokens["operator"], "Idempotency-Key": "stop"}
    with full.database() as db:
        job = tasks.claim(db)
        assert not tasks.claim(db)
        for _ in range(16):
            full.emit(db, job, "task.step", step="verified")
    assert client.post(path+"/cancel", headers=headers, json={"expected_version": 1}).status_code == 409
    stop = client.post(path+"/cancel", headers=headers, json={"expected_version": 2})
    assert stop.json()["state"] == "cancelled"
    with full.database() as db, pytest.raises(InterruptedError):
        tasks.fenced(db, job)
    for role in tokens:
        resp = client.get(path+"/events?after=16", headers=tokens[role])
        assert resp.text.startswith("id: 17\n") and resp.text.count("task.end") == 1
    with full.database() as db:
        db.execute("DELETE FROM events WHERE seq<=16")
    assert client.get(path+"/events", headers=headers).status_code == 410
    assert client.get(path+"/events", headers={**headers,"Last-Event-ID": "16"}).status_code == 200
    with full.database() as db:
        db.execute("UPDATE identities SET stores=ARRAY['store_002']")
    for role in tokens:
        for route in (path, path+"/events"):
            assert client.get(route, headers=tokens[role]).status_code == 403


def test_rebuild_resume_and_inputs(full_client, full_db):
    client, tokens = full_client
    task = submit(client, tokens, goal="近7天这个渠道成交").json()
    assert task["state"] == "waiting_input"
    path = "/api/tasks/" + task["task_id"]
    response = client.post(path+"/inputs", json={"expected_version": 1, "channel": "抖音小店"},
        headers={**tokens["operator"], "Idempotency-Key":"answer"})
    assert response.status_code == 202
    if full_db.full_redis_url:
        redis, queue = worker.publish(True)
        redis.delete(queue)
        worker.publish(True)
        assert redis.rpop(queue).decode() == task["task_id"]
    with full.database() as db:
        old = tasks.claim(db)
        db.execute("UPDATE tasks SET expires=now()-interval '10 seconds'")
    def finish(t):
        assert old["lease"] != t["lease"]
        assert t["spec"]["context"]["channel"] == "抖音小店"
        return "failed", {}
    assert worker.once(finish)
    assert not worker.once(finish)
    current = client.get(path, headers=tokens["operator"]).json()
    res = client.post(path+"/retry", json={"expected_version": current["version"]},
                      headers={**tokens["operator"], "Idempotency-Key": "retry"})
    assert res.json()["task_id"] != task["task_id"]
    with full.database() as db:
        assert db.execute("SELECT count(*) AS n FROM budgets").fetchone()["n"] == 1
