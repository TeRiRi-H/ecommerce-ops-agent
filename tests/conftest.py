"""Keep API tests independent of local accounts, sessions and saved plans."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app.config import get_settings


@pytest.fixture(autouse=True)
def isolated_workbench(tmp_path, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "full_dsn", "")
    monkeypatch.setattr(cfg, "workbench_db", str(tmp_path / "workbench.sqlite3"))
    monkeypatch.setattr(cfg, "workbench_mode", "auto")
    monkeypatch.setattr(cfg, "environment", "development")
    monkeypatch.setattr(cfg, "duckdb_path", ":memory:")
    monkeypatch.setattr(cfg, "demo_mode_only", True)


@pytest.fixture
def full_db(monkeypatch):
    import os
    import uuid
    from psycopg import sql
    from app.services import full

    dsn = os.getenv("TEST_FULL_DSN")
    if not dsn:
        pytest.skip("requires isolated TEST_FULL_DSN")
    cfg = get_settings()
    name = "tests_" + uuid.uuid4().hex
    monkeypatch.setattr(cfg, "full_dsn", dsn)
    monkeypatch.setattr(cfg, "full_schema", name)
    monkeypatch.setattr(cfg, "full_redis_url", os.getenv("TEST_REDIS_URL", ""))
    try:
        full.migrate()
        yield cfg
    finally:
        with full.database() as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(name)))


@pytest.fixture
def full_client(full_db):
    from fastapi.testclient import TestClient
    from app.services import full
    from server import app

    with TestClient(app, client=(full_db.full_schema, 50000)) as client:
        tokens = {}
        for role in full.CAPABILITIES:
            full.provision(role, "integration-test", role, ["store_001"])
            token = full.login(role, "integration-test")["token"]
            tokens[role] = {"Authorization": "Bearer " + token}
        yield client, tokens
