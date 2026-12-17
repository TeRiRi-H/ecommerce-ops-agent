"""Postgres owns the queue. Redis transports disposable wake-ups only."""
from app.infrastructure import telemetry
import time

from redis import Redis, RedisError

from app.config import get_settings
from app.services import full, task_store as tasks
from app.services.tasks import recovery
from app.services.planning import receipts
from fastapi import HTTPException


def publish(rebuild=False):
    cfg = get_settings()
    if not cfg.full_redis_url:
        return None
    redis = Redis.from_url(cfg.full_redis_url, socket_timeout=3, socket_connect_timeout=1)
    queue = f"tasks:{cfg.full_schema}:{full.space()}"
    try:
        with full.database() as db:
            rows = db.execute("""SELECT o.task_id FROM outbox o JOIN tasks t USING(space,store_id,task_id)
                WHERE o.space=%s AND t.state='queued' AND o.version=t.version AND (NOT sent OR %s)
                LIMIT 100 FOR UPDATE OF o SKIP LOCKED""", (full.space(), rebuild)).fetchall()
            for row in rows:
                redis.lpush(queue, row["task_id"])
                redis.ltrim(queue, 0, 99)
                db.execute("UPDATE outbox SET sent=true WHERE space=%s AND task_id=%s",
                           (full.space(), row["task_id"]))
        return redis, queue
    except RedisError:
        return None


def once(execute):
    with full.database() as db:
        if get_settings().knowledge_enabled:
            from app.services.knowledge.maintenance import sweep
            sweep(db)
        receipts.deliver(db)
        job = tasks.claim(db)
    if not job:
        return False
    try:
        if job["result"].get("plan"):
            recovery.resume(job)
            return True
        prepared = None
        try:
            with telemetry.span('worker.execute',job['spec'].get('traceparent')):
                state, result = execute(job)
            if state=="completed" and job["spec"].get("supply"):
                prepared = recovery.prepare(job,result)
        except HTTPException as exc:
            state,result = "partial",{**result,"gap":exc.detail}
        except Exception:
            state, result = "failed", {"gap": "执行中断，请检查运行环境"}
        with full.database() as db:
            task = tasks.fenced(db, job)
            try:
                tasks.check_owner(db, task)
                if prepared:
                    try:
                        state,result = recovery.finalize(db,task,result,prepared)
                    except HTTPException as exc:
                        state,result = "partial",{**result,"gap":exc.detail}
            except PermissionError:
                state, result = "failed", {"gap": "委托权限已撤销"}
            tasks.transition(db, task, state, result)
    except InterruptedError:
        pass
    return True


def serve(execute):
    full.migrate()
    publish(rebuild=True)
    while True:
        try:
            worked = once(execute)
        except Exception:
            # An unacknowledged lease will expire. Rollback keeps all revisions and debits together.
            import logging
            logging.getLogger(__name__).error("任务提交中断，等待租约过期后核对回执")
            time.sleep(2)
            continue
        if worked:
            continue
        wake = publish()
        if wake:
            try:
                wake[0].brpop(wake[1], timeout=2)
                continue
            except RedisError:
                pass
        time.sleep(2)


if __name__ == "__main__":
    from app.services.runtime.supervisor import execute
    serve(execute)
