import os

import pytest
from apscheduler.triggers.cron import CronTrigger
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from redis import Redis

from app.services import full


def test_upgrade_guard(full_db, monkeypatch):
    # 在独立命名空间重建 v1.2，模拟兼容和旧版进程分别启动。
    migrations = full.MIGRATIONS
    monkeypatch.setattr(full_db, "full_schema", full_db.full_schema + "_old")
    from psycopg import sql
    try:
        old = migrations[:3]
        monkeypatch.setattr(full, "MIGRATIONS", old)
        full.migrate()
        full.migrate()
        full.provision("existing", "migration-test", "operator", ["store_001"])
        monkeypatch.setattr(full, "MIGRATIONS", [*migrations, "CREATE TABLE upgrade_probe(i int)"])
        full.migrate()
        full.migrate()
        assert full.login("existing", "migration-test")["token"]
        monkeypatch.setattr(full, "MIGRATIONS", old)
        with pytest.raises(RuntimeError, match="版本较新"):
            full.migrate()
    finally:
        with full.database() as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(full_db.full_schema)))


def test_scheduler_and_receiver():
    assert CronTrigger.from_crontab("0 9 * * *", timezone="Asia/Shanghai")
    receiver = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(receiver))
    with provider.get_tracer("test").start_as_current_span("probe"):
        pass
    assert [s.name for s in receiver.get_finished_spans()] == ["probe"]
    provider.shutdown()


@pytest.mark.skipif(os.getenv("TEST_KNOWLEDGE") != "1", reason="isolated integration only")
def test_live_services(full_db):
    import pika
    from minio import Minio
    assert Redis.from_url(full_db.full_redis_url).ping()
    with full.database() as db:
        assert db.execute("SELECT '[1,2]'::public.vector IS NOT NULL AS ok").fetchone()["ok"]
    with pika.BlockingConnection(pika.URLParameters(full_db.knowledge_amqp)) as conn:
        assert conn.channel().is_open
    client = Minio(full_db.knowledge_endpoint, full_db.knowledge_access,
                   full_db.knowledge_secret, secure=full_db.knowledge_tls)
    assert isinstance(client.bucket_exists("xingfan-knowledge"), bool)
