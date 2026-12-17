from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from app.services import full
from app.services.knowledge import maintenance as m


def test_windows_and_cache(full_db, monkeypatch):
    with full.database() as db:
        db.execute(
            """INSERT INTO knowledge_documents VALUES
            (%s,'store_001','v','a','sha','obj','owner','active',now(),now())""",
            (full.space(),),
        )
    today = datetime.now(timezone.utc)
    m.schedule(today - timedelta(days=2))
    monkeypatch.setattr(full_db, "full_redis_url", "redis://127.0.0.1:1")
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(m.schedule, [today, today]))
    with full.database() as db:
        assert db.execute("SELECT count(*) n FROM knowledge_windows").fetchone()["n"] == 3
        assert m.sweep(db)
        assert db.execute("SELECT state FROM knowledge_documents").fetchone()["state"] == "expired"
