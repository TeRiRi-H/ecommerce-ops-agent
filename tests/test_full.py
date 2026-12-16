import psycopg
import pytest
from fastapi import HTTPException

from app.services import full
from app.services.accounts import digest


def test_atomic_migrations(full_db, monkeypatch):
    full.migrate()
    assert full_db.db is None
    versions = len(full.MIGRATIONS)
    monkeypatch.setattr(full, "MIGRATIONS", [*full.MIGRATIONS, "CREATE TABLE probe (id int); SELECT 1/0"])
    with pytest.raises(psycopg.errors.DivisionByZero):
        full.migrate()
    with full.database() as db:
        assert db.execute("SELECT max(version) AS n FROM revisions").fetchone()["n"] == versions
        assert db.execute("SELECT to_regclass('probe') AS t").fetchone()["t"] is None


def test_full_scope_and_revocation(full_client):
    client, tokens = full_client
    assert client.get("/api/stores", headers={"X-Demo-Role": "admin"}).status_code == 401
    for role, headers in tokens.items():
        data = client.get("/api/stores", headers=headers).json()
        assert data["user"]["role"] == role and len(data["stores"]) == 1
        actor = full.identity(digest(headers["Authorization"][7:]))
        with pytest.raises(HTTPException):
            full.authorize(actor, "store_002")
        if role in ("operator", "reviewer"):
            with pytest.raises(HTTPException):
                full.authorize(actor, "store_001", "configure")
        client.delete("/api/session", headers=headers)
        assert client.get("/api/stores", headers=headers).status_code == 401
