import json
import time
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.services import full, task_store as tasks
from app.services.accounts import Identity, current_user
from app.services.dialogue import Channel, PERIOD_RE

router = APIRouter(tags=["tasks"])
Token = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=100)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Scope(Payload):
    period: str | None = Field(default=None, pattern=PERIOD_RE)
    channel: Channel | None = None


class Create(Payload):
    store_id: str
    goal: str = Field(min_length=1, max_length=256)
    mode: Literal["read_only", "collaborative"] = "read_only"
    scope: Scope = Scope()
    requested_actions: list[Literal["investigate"]] = Field(default=["investigate"], max_length=1, min_length=1)


class Change(Scope):
    expected_version: int = Field(ge=1)
    reason: str = Field(default="", max_length=120)


@router.post("/tasks", status_code=202)
def create_task(body: Create, token: Token, user: Identity, background: BackgroundTasks):
    from app.worker import publish
    background.add_task(publish)
    full.authorize(user, body.store_id, "create")
    with full.database() as db:
        return tasks.command(db, user, body.store_id, "create", token, body.model_dump(),
            lambda: tasks.create(db, user, body.store_id, tasks.specification(body)))


@router.get("/tasks")
def feed(store_id: str, user: Identity, state: str = "", cursor: int = Query(0, ge=0)):
    full.authorize(user, store_id)
    with full.database() as db:
        rows = db.execute("""SELECT * FROM tasks WHERE space=%s AND store_id=%s
            AND (%s='' OR state=%s) ORDER BY created DESC,task_id LIMIT 31 OFFSET %s""",
            (full.space(), store_id, state, state, cursor)).fetchall()
        return {"tasks": [tasks.summary(t) for t in rows[:30]],
                "cursor": cursor + 30 if len(rows) > 30 else None}


@router.get("/tasks/{tid}")
def detail(tid: str, user: Identity):
    with full.database() as db:
        task = full.task_row(db, tid, True)
        full.authorize(user, task["store_id"])
        return tasks.detail(db, task, user)


def change(tid, body, token, user, action):
    with full.database() as db:
        task = full.task_row(db, tid, True)
        full.authorize(user, task["store_id"], "control", task)
        return tasks.command(db, user, task["store_id"], tid + "/" + action, token, body.model_dump(),
                             lambda: tasks.control(db, task, user, action, body))


@router.post("/tasks/{tid}/cancel")
def cancel(tid: str, body: Change, token: Token, user: Identity):
    return change(tid, body, token, user, "cancel")


@router.post("/tasks/{tid}/retry", status_code=202)
def retry(tid: str, body: Change, token: Token, user: Identity):
    return change(tid, body, token, user, "retry")


@router.post("/tasks/{tid}/inputs", status_code=202)
def inputs(tid: str, body: Change, token: Token, user: Identity):
    return change(tid, body, token, user, "inputs")


def batch(tid, after, user):
    with full.database() as db:
        t = full.task_row(db, tid)
        full.authorize(user, t["store_id"])
        rows = db.execute("""SELECT seq,kind,payload FROM events WHERE space=%s AND store_id=%s
            AND task_id=%s AND seq>%s AND seq<=%s ORDER BY seq LIMIT 100""",
            (*full.key(t), after, t["last_seq"])).fetchall()
        if (after > t["last_seq"] or after < t["last_seq"] and not rows or
                any(row["seq"] != after + i for i, row in enumerate(rows, 1))):
            raise HTTPException(410, "请重新读取详情")
        return t, rows


@router.get("/tasks/{tid}/events")
def events(tid: str, request: Request, user: Identity, after: int = Query(0, ge=0),
           last_event_id: int | None = Header(None, ge=0)):
    cursor = after if last_event_id is None else last_event_id
    initial = batch(tid, cursor, user)

    def stream():
        t, rows = initial
        position = cursor
        deadline = time.monotonic() + 15
        try:
            while True:
                for row in rows:
                    full.authorize(current_user(request), t["store_id"])
                    position = row["seq"]
                    data = {"task_id": tid, "seq": position, **row["payload"]}
                    yield f"id: {position}\nevent: {row['kind']}\ndata: {json.dumps(data)}\n\n"
                if position >= t["last_seq"]:
                    if t["state"] not in ("queued", "running") or time.monotonic() > deadline:
                        return
                    time.sleep(0.65)
                t, rows = batch(tid, position, current_user(request))
        except HTTPException:
            return  # Reconnect will receive 401 / 403 / 410 before headers.
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


class Binding(Payload):
    expected_version: int = Field(ge=0)
    default: str
    roles: dict[str, str]
    fallback: str | None = None


@router.get("/agent-settings/{store}")
def configuration(store: str, user: Identity):
    from app.services.runtime import models
    from app.services.skill_catalog import directory
    full.authorize(user, store, "configure")
    with full.database() as db:
        return {**models.settings(db, store), "options": models.options(store), "skills": list(directory())}


@router.post("/agent-settings/{store}")
def bind(store: str, user: Identity, token: Token, body: Binding):
    from app.services.runtime import models
    full.authorize(user, store, "configure")
    with full.database() as db:
        return tasks.command(db, user, store, "binding", token, body.model_dump(),
                             lambda: models.configure(db, store, body))
