from uuid import uuid4
import os

from app.infrastructure import events
from app.services import full
from app.services.knowledge import documents, search, maintenance

BASE = "/api/knowledge/store_001"


def test_review_and_expiry(full_client, monkeypatch):
    client, headers = full_client
    live = os.getenv("TEST_KNOWLEDGE") == "1"
    if live:
        import pika

        store = documents.client()
        if not store.bucket_exists(documents.BUCKET):
            store.make_bucket(documents.BUCKET)
    else:
        data = {}
        monkeypatch.setattr(documents, "upload", data.__setitem__)
        monkeypatch.setattr(documents, "download", lambda r: data[r["object_key"]])

    def post(path, role="operator", status=200, **body):
        r = client.post(BASE + path, json=body, headers={**headers[role], "Idempotency-Key": uuid4().hex})
        assert r.status_code == status, r.text
        return r.json()

    def get(path="/search?q=P103"):
        r = client.get(BASE + path, headers=headers["operator"])
        assert r.status_code == 200, r.text
        return r.json()

    h = {**headers["operator"], "Idempotency-Key": uuid4().hex}
    files = {"file": ("policy.txt", "P103 箱规 24".encode(), "text/plain")}
    r = client.post(BASE + "/preview", files=files, headers=h)
    assert r.status_code == 202, r.text
    v = r.json()["version"]
    assert client.post(BASE + "/preview", files=files, headers=h).json() == r.json()
    if live:
        with pika.BlockingConnection(pika.URLParameters(full.get_settings().knowledge_amqp)) as conn:
            ch = events.channel(conn)
            for _ in range(8):
                events.pump(ch, search.handle)
            for sub in events.SUBSCRIBERS:
                ch.queue_delete(events.namespace() + "." + sub)
            ch.exchange_delete(events.namespace())
    else:
        for _ in range(2):
            sent = []
            assert events.dispatch(sent.append)
            events.consume(r.json()["event_id"], sent[0]["consumer"], search.handle)
    overview = get("")
    assert len(overview["deliveries"]) == 2
    assert {d["state"] for d in overview["deliveries"]} == {"done"}, overview
    assert all(d["traceparent"] for d in overview["deliveries"])
    assert not get()["citations"]
    post("/activate", status=403, version=v)
    post("/activate", "reviewer", version=v)
    assert client.get(BASE + "/file/" + v, headers=headers["operator"]).status_code == 200
    assert client.get("/api/knowledge/store_002/file/" + v, headers=headers["operator"]).status_code == 403

    def propose(**extra):
        return post("/review", action="propose", version=v, note="按供应商确认", **extra)["id"]

    mid = propose(sku="P103", pack=24)
    assert not get()["advice"]
    post("/review", action="edit", id=mid, revision=1, note="24 件")
    post("/review", "reviewer", 409, action="confirm", id=mid, revision=1)
    post("/review", "reviewer", action="confirm", id=mid, revision=2)
    assert get()["conflicts"][0]["current_pack"] == 12
    assert not get()["advice"]
    assert len(get("/history/" + mid)) == 3
    replacement = propose(sku="P103", pack=12, replaces=mid)
    post("/review", "reviewer", action="confirm", id=replacement, revision=1)
    assert get()["advice"][0]["id"] == replacement
    post("/review", "reviewer", action="reject", id=propose(), revision=1)
    with full.database() as db:
        db.execute("UPDATE knowledge_documents SET expires=now()")
    assert not get()["citations"]
    assert client.get(BASE + "/file/" + v, headers=headers["operator"]).status_code == 404
    maintenance.schedule()
    with full.database() as db:
        assert maintenance.sweep(db)
        assert (
            db.execute("SELECT state FROM business_memory WHERE id=%s", (replacement,)).fetchone()["state"]
            == "expired"
        )
