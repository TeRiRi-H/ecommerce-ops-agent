import pytest
from fastapi import HTTPException

from app.infrastructure import events
from app.services import full
from app.services.accounts import User


def test_redelivery_and_poison(full_db):
    with full.database() as db:
        eid = events.enqueue(db, "store_001", "v1")
        assert events.enqueue(db, "store_001", "v1") == eid
    with pytest.raises(OSError):
        events.dispatch(lambda _: (_ for _ in ()).throw(OSError()))
    with full.database() as db:
        db.execute(
            "UPDATE domain_outbox SET due=now(),schema_version=CASE WHEN consumer='notice' THEN 2 ELSE 1 END"
        )
    sent = []
    assert events.dispatch(sent.append)
    assert events.dispatch(sent.append)
    done = []
    for _ in range(2):
        for row in reversed(sent):
            events.consume(eid, row["consumer"], lambda db, r: done.append(r["consumer"]))
    assert done == ["index"]
    with full.database() as db:
        assert db.execute("SELECT count(*) n FROM consumer_inbox").fetchone()["n"] == 1
        for role in ("operator", "admin"):
            user = User("full", role, role, ("store_001",))
            if role == "operator":
                with pytest.raises(HTTPException):
                    events.replay(db, user, "store_001", eid, "notice", "验证")
            else:
                assert events.replay(db, user, "store_001", eid, "notice", "验证")["event_id"] == eid
        assert db.execute("SELECT count(*) n FROM replay_audit").fetchone()["n"] == 1
