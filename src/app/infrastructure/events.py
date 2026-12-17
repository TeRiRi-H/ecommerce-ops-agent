"""PostgreSQL owns delivery attempts. RabbitMQ only carries opaque references."""

from app.infrastructure import telemetry
import hashlib
import logging
import time
from uuid import uuid4

import pika

from app.config import get_settings
from app.services import full

LOG = logging.getLogger(__name__)
TOPIC = "knowledge.index.requested"
SUBSCRIBERS = ("index", "notice")


def enqueue(db, store: str, ref: str) -> str:
    eid = uuid4().hex
    for name in SUBSCRIBERS:
        row = db.execute(
            """INSERT INTO domain_outbox(space,store_id,event_id,consumer,ref,topic,traceparent)
            VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(space,store_id,topic,ref,consumer)
            DO UPDATE SET ref=excluded.ref RETURNING event_id""",
            (full.space(), store, eid, name, ref, TOPIC, telemetry.parent()),
        ).fetchone()
        eid = row["event_id"]
    return eid


def replay(db, user, store: str, eid: str, consumer: str, reason: str) -> dict:
    from fastapi import HTTPException

    full.authorize(user, store, "configure")
    if not reason.strip():
        raise HTTPException(422, "需要填写重放原因")
    key = full.space(), store, eid, consumer
    changed = db.execute(
        """UPDATE domain_outbox SET state='pending',attempts=0,due=now(),fault=NULL
        WHERE space=%s AND store_id=%s AND event_id=%s AND consumer=%s AND state='dead'""",
        key,
    )
    if not changed.rowcount:
        raise HTTPException(409, "没有可重放的死信")
    db.execute("INSERT INTO replay_audit VALUES (%s,%s,%s,%s,%s,%s,now())", (*key, user.name, reason))
    return {"event_id": eid}


def claim() -> dict | None:
    with full.database() as db:
        row = db.execute(
            """SELECT * FROM domain_outbox WHERE space=%s
            AND state IN ('pending','sent','sending') AND due<=now()
            ORDER BY due LIMIT 1 FOR UPDATE SKIP LOCKED""",
            (full.space(),),
        ).fetchone()
        if row:
            db.execute(
                """UPDATE domain_outbox SET state='sending',due=now()+interval '30 seconds'
                WHERE space=%s AND event_id=%s AND consumer=%s""",
                key(row),
            )
        return row


def key(row: dict) -> tuple:
    return row["space"], row["event_id"], row["consumer"]


def failure(row: dict, code: str, *, terminal: bool = False) -> None:
    with full.database() as db:
        db.execute(
            """UPDATE domain_outbox SET attempts=attempts+1, fault=%s,
            state=CASE WHEN attempts>=3 OR %s THEN 'dead' ELSE 'pending' END,
            due=now()+power(2,least(attempts,6))*interval '1 second'
            WHERE space=%s AND event_id=%s AND consumer=%s AND state NOT IN ('done','dead')""",
            (code, terminal, *key(row)),
        )
    LOG.warning("delivery %s %s %s", row["event_id"], row["consumer"], code)


def dispatch(send) -> bool:
    row = claim()
    if not row:
        return False
    try:
        with telemetry.span("message.publish", row["traceparent"]):
            send(row)
    except (pika.exceptions.AMQPError, OSError):
        failure(row, "unconfirmed")
        raise
    with full.database() as db:
        db.execute(
            """UPDATE domain_outbox SET state='sent',due=now()+interval '90 seconds'
            WHERE space=%s AND event_id=%s AND consumer=%s AND state='sending'""",
            key(row),
        )
    return True


def consume(eid: str, name: str, handle) -> None:
    with full.database() as db:
        row = db.execute(
            """SELECT * FROM domain_outbox WHERE space=%s AND event_id=%s
            AND consumer=%s FOR UPDATE""",
            (full.space(), eid, name),
        ).fetchone()
        if not row or row["state"] in ("done", "dead", "pending"):
            return
        invalid = row["schema_version"] != 1 or row["topic"] != TOPIC
        if not invalid:
            try:
                # 业务回执、通知或索引写入同一事务。失败回滚至保存点再登记重试。
                with db.transaction():
                    db.execute(
                        "INSERT INTO consumer_inbox(space,event_id,consumer) VALUES (%s,%s,%s)", key(row)
                    )
                    with telemetry.span("message." + name, row["traceparent"]):
                        handle(db, row)
                    db.execute(
                        """UPDATE domain_outbox SET state='done',fault=NULL WHERE
                        space=%s AND event_id=%s AND consumer=%s""",
                        key(row),
                    )
                return
            except Exception:
                LOG.error("subscriber interrupted %s %s", eid, name)
    failure(row, "invalid_schema" if invalid else "consumer_error", terminal=invalid)


def namespace() -> str:
    scope = get_settings().full_schema + ":" + full.space()
    return "xf." + hashlib.sha256(scope.encode()).hexdigest()[:24]


def channel(conn):
    ch = conn.channel()
    ch.exchange_declare(namespace(), exchange_type="topic", durable=True)
    for name in SUBSCRIBERS:
        queue = namespace() + "." + name
        ch.queue_declare(queue, durable=True)
        ch.queue_bind(queue, namespace(), TOPIC + "." + name)
    ch.confirm_delivery()
    return ch


def pump(ch, handle) -> bool:
    def send(row):
        ch.basic_publish(
            namespace(),
            TOPIC + "." + row["consumer"],
            row["event_id"].encode(),
            properties=pika.BasicProperties(delivery_mode=2),
            mandatory=True,
        )

    active = dispatch(send)
    for name in SUBSCRIBERS:
        method, _, body = ch.basic_get(namespace() + "." + name, auto_ack=False)
        if method:
            consume(body.decode("ascii", errors="replace"), name, handle)
            ch.basic_ack(method.delivery_tag)
            active = True
    return active


def serve(handle) -> None:
    params = pika.URLParameters(get_settings().knowledge_amqp)
    params.blocked_connection_timeout = 10
    while True:
        try:
            with pika.BlockingConnection(params) as conn:
                ch = channel(conn)
                while True:
                    if not pump(ch, handle):
                        conn.sleep(0.5)
        except (pika.exceptions.AMQPError, OSError):
            LOG.warning("broker unavailable, reconnecting")
            time.sleep(3)
