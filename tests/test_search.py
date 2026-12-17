from app.services import full
from app.services.accounts import User
from app.services.knowledge import documents, search
from fastapi import HTTPException
import pytest


def indexed(db, user, store, text):
    v = documents.preview(db, user, store, "政策.md", text.encode(), 1)["version"]
    search.handle(db, {"space": full.space(), "store_id": store, "consumer": "index", "ref": v})
    documents.activate(db, store, v, "")
    return v


def test_isolation_and_stale_cache(full_db, monkeypatch):
    blobs = {}
    monkeypatch.setattr(documents, "upload", blobs.__setitem__)
    monkeypatch.setattr(documents, "download", lambda row: blobs[row["object_key"]])
    actor = User("full", "op", "operator", ("store_001", "store_002"))
    with full.database() as db:
        one = indexed(db, actor, "store_001", "供应商甲 箱规 12")
        indexed(db, actor, "store_002", "供应商甲 箱规 24")

        def lookup():
            return search.search(db, actor, "store_001", "箱规")["citations"]

        assert [r["content"] for r in lookup()] == ["供应商甲 箱规 12"]
        if search.vector_ready(db):
            assert search.search(db, actor, "store_001", "每箱")["citations"]
        assert not search.search(db, actor, "store_001", "zzzyx")["citations"]
        with pytest.raises(HTTPException):
            search.search(db, User("full", "op", "operator", ("store_002",)), "store_001", "箱规")
        db.execute("UPDATE knowledge_documents SET expires=now() WHERE version=%s", (one,))
        assert not lookup()
        monkeypatch.setattr(full_db, "knowledge_enabled", False)
        with pytest.raises(HTTPException):
            lookup()
