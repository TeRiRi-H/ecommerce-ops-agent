import hashlib
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, Response
from pydantic import Field

from app.api.routers.tasks import Payload, Token
from app.config import get_settings
from app.infrastructure import events
from app.services import full
from app.services.accounts import Identity
from app.services.knowledge import documents, review, search
from app.services.task_store import command

router = APIRouter(prefix="/knowledge/{store}", tags=["knowledge"])


def check(user, store, ability="read"):
    full.authorize(user, store, ability)
    if not get_settings().knowledge_enabled:
        raise HTTPException(503, "知识库已停用")


@router.get("")
def overview(store: str, user: Identity):
    check(user, store)
    with full.database() as db:
        scope = full.space(), store
        docs = db.execute(
            """SELECT version,filename,author,expires,state,expires<=now() expired,
          (SELECT count(*) FROM knowledge_parts p WHERE p.space=d.space AND p.store_id=d.store_id
             AND p.version=d.version) parts
          FROM knowledge_documents d WHERE space=%s AND store_id=%s ORDER BY created DESC""",
            scope,
        ).fetchall()
        deliveries = db.execute(
            """SELECT ref,event_id,consumer,state,attempts,fault,traceparent FROM domain_outbox
          WHERE space=%s AND store_id=%s ORDER BY created DESC,consumer LIMIT 50""",
            scope,
        ).fetchall()
        return {"documents": docs, "memory": review.listing(db, store), "deliveries": deliveries}


@router.post("/preview", status_code=202)
def preview(
    store: str,
    user: Identity,
    token: Token,
    file: UploadFile = File(...),
    days: int = Form(30, ge=1, le=365),
):
    check(user, store, "create")
    if file.content_type not in (
        "text/plain",
        "text/markdown",
        "application/octet-stream",
        "text/x-markdown",
    ):
        raise HTTPException(422, "请上传纯文本或 Markdown")
    data = file.file.read(documents.MAX_SIZE + 1)
    name = file.filename or ""
    with full.database() as db:
        return command(
            db,
            user,
            store,
            "knowledge.upload",
            token,
            {"name": name, "sha": hashlib.sha256(data).hexdigest(), "days": days},
            lambda: documents.preview(db, user, store, name, data, days),
        )


class Activation(Payload):
    version: str
    previous: str = ""


@router.post("/activate")
def activate(store: str, user: Identity, token: Token, body: Activation):
    check(user, store, "review_memory")
    with full.database() as db:
        return command(
            db,
            user,
            store,
            "knowledge.activate",
            token,
            body.model_dump(),
            lambda: documents.activate(db, store, body.version, body.previous),
        )


@router.get("/file/{version}")
def file(store: str, version: str, user: Identity):
    check(user, store)
    with full.database() as db:
        row = db.execute(
            """SELECT * FROM knowledge_documents WHERE space=%s AND store_id=%s AND version=%s
            AND expires>now() AND state IN ('ready','active')""",
            (full.space(), store, version),
        ).fetchone()
        if not row:
            raise HTTPException(404, "引用已失效")
        return Response(
            documents.download(row),
            media_type="text/plain",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )


@router.get("/search")
def retrieve(store: str, user: Identity, q: str = Query(min_length=1, max_length=120), task_id: str = ""):
    check(user, store)
    with full.database() as db:
        result = search.search(db, user, store, q, task_id)
        sources = {(r["version"], r["part"]) for r in result["citations"]}
        confirmed = [
            r
            for r in review.listing(db, store)
            if r["state"] == "confirmed" and (r["version"], r["part"]) in sources
        ]
        return {
            **result,
            "advice": [r for r in confirmed if not r["conflict"]],
            "conflicts": [r for r in confirmed if r["conflict"]],
        }


@router.post("/review")
def decide(store: str, user: Identity, token: Token, body: review.Change):
    check(user, store, "create" if body.action in ("propose", "edit") else "review_memory")
    with full.database() as db:
        return command(
            db,
            user,
            store,
            "knowledge.review",
            token,
            body.model_dump(),
            lambda: review.change(db, user, store, body),
        )


@router.get("/history/{mid}")
def history(store: str, user: Identity, mid: str):
    check(user, store)
    with full.database() as db:
        return db.execute(
            """SELECT revision,actor,operation,snapshot,created FROM memory_log
            WHERE space=%s AND store_id=%s AND id=%s ORDER BY revision""",
            (full.space(), store, mid),
        ).fetchall()


class Replay(Payload):
    event_id: str
    consumer: Literal["index", "notice"]
    reason: str = Field(min_length=1, max_length=150)


@router.post("/replay")
def replay(store: str, user: Identity, token: Token, body: Replay):
    check(user, store, "configure")
    with full.database() as db:
        return command(
            db,
            user,
            store,
            "knowledge.replay",
            token,
            body.model_dump(),
            lambda: events.replay(db, user, store, body.event_id, body.consumer, body.reason),
        )
