"""Store-day jobs persist across scheduler restarts, including missed windows."""

import hashlib
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from fastapi import HTTPException
from redis import Redis, RedisError

from app.config import get_settings
from app.services import full

LOG = logging.getLogger(__name__)
LIMIT = """local n=redis.call('INCR',KEYS[1])
if n==1 then redis.call('EXPIRE',KEYS[1],60) end
return n"""


def cache_key(store: str, *args) -> str:
    cfg = get_settings()
    return (
        "knowledge:"
        + hashlib.sha256(repr((cfg.full_schema, full.space(), store, args)).encode()).hexdigest()
    )


def cache(op, *args):
    url = get_settings().full_redis_url
    if not url:
        return None
    try:
        with Redis.from_url(url, socket_timeout=0.4, socket_connect_timeout=0.4) as conn:
            return op(conn, *args)
    except RedisError:
        LOG.warning("knowledge cache unavailable, using database")
        return None


def throttle(store: str, actor: str) -> None:
    n = cache(lambda r: r.eval(LIMIT, 1, cache_key(store, actor, "rpm")))
    if n and n > 60:
        raise HTTPException(429, "检索频繁，请稍后重试")


def schedule(now: datetime | None = None) -> None:
    zone = ZoneInfo(get_settings().knowledge_timezone)
    day = (now or datetime.now(zone)).astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    if cache(lambda r: bool(r.set(cache_key("*", "tick", day.isoformat()), 1, nx=True, ex=20))) is False:
        return
    with full.database() as db:
        for row in db.execute(
            """SELECT DISTINCT store_id FROM knowledge_documents WHERE space=%s""", (full.space(),)
        ):
            store = row["store_id"]
            last = db.execute(
                "SELECT max(starts) last FROM knowledge_windows WHERE space=%s AND store_id=%s",
                (full.space(), store),
            ).fetchone()["last"]
            start = last.astimezone(zone) + timedelta(days=1) if last else day
            while start <= day:
                db.execute(
                    """INSERT INTO knowledge_windows(space,store_id,starts) VALUES (%s,%s,%s)
                              ON CONFLICT DO NOTHING""",
                    (full.space(), store, start),
                )
                start += timedelta(days=1)


def sweep(db) -> bool:
    row = db.execute(
        """SELECT * FROM knowledge_windows WHERE space=%s AND done IS NULL
        AND starts<=now() ORDER BY starts LIMIT 1 FOR UPDATE SKIP LOCKED""",
        (full.space(),),
    ).fetchone()
    if not row:
        return False
    from app.services.knowledge.review import expire

    scope = full.space(), row["store_id"]
    expire(db, scope)
    db.execute(
        """UPDATE knowledge_documents SET state='expired' WHERE space=%s AND store_id=%s
        AND state IN ('active','ready','indexing') AND expires<=now()""",
        scope,
    )
    db.execute(
        """UPDATE knowledge_windows SET done=now() WHERE space=%s AND store_id=%s
        AND starts=%s AND job=%s""",
        (*scope, row["starts"], row["job"]),
    )
    return True


if __name__ == "__main__":
    full.migrate()
    schedule()
    scheduler = BlockingScheduler(timezone=get_settings().knowledge_timezone)
    scheduler.add_job(schedule, "interval", minutes=1, coalesce=True, max_instances=1)
    scheduler.start()
