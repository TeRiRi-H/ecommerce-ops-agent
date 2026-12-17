from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.services import full
from app.services.knowledge import documents


@pytest.fixture
def bucket(monkeypatch):
    objects = {}
    monkeypatch.setattr(documents, "upload", objects.__setitem__)
    monkeypatch.setattr(documents, "download", lambda row: objects[row["object_key"]])
    return objects


def test_text_structure():
    assert documents.paragraphs("段一\n\n段二\f下一页".encode())[-1] == (2, 3, "下一页")
    for invalid in (b"", b"\x00", b"\xff", b"x" * 256001):
        with pytest.raises(HTTPException):
            documents.paragraphs(invalid)


def test_version_fencing(full_db, bucket):
    with full.database() as db:
        user = SimpleNamespace(name="alice")
        one, two = [
            documents.preview(db, user, store, "制度.md", b"sku", 2)["version"]
            for store in ("store_001", "store_002")
        ]
        assert len(bucket) == 2
        with pytest.raises(HTTPException):
            documents.activate(db, "store_001", two, "")
        db.execute("UPDATE knowledge_documents SET state='ready'")
        assert documents.activate(db, "store_001", one, "")["state"] == "active"
        newer = documents.preview(db, user, "store_001", "制度.md", b"revised", 2)["version"]
        db.execute("UPDATE knowledge_documents SET state='ready' WHERE version=%s", (newer,))
        with pytest.raises(HTTPException):
            documents.activate(db, "store_001", newer, "")
        assert documents.activate(db, "store_001", newer, one)
