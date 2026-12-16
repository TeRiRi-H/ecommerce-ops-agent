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
    mode: Literal["read_only", "collaborative", "authorized"] = "read_only"
    skus: list[str] = Field(default_factory=list,max_length=200)
    scope: Scope = Scope()
    requested_actions: list[Literal["investigate","create_draft","submit"]] = Field(default=["investigate"], max_length=3, min_length=1)


class Change(Scope):
    expected_version: int = Field(ge=1)
    reason: str = Field(default="", max_length=120)


@router.post("/tasks", status_code=202)
def create_task(body: Create, token: Token, user: Identity, background: BackgroundTasks):
    full.authorize(user, body.store_id, "create")
    if body.mode!="read_only" and user.role!="operator":
        raise HTTPException(403,"仅运营可委托补货")
    from app.worker import publish
    background.add_task(publish)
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
def detail(tid: str, user: Identity, request: Request):
    with full.database() as db:
        task = full.task_row(db, tid, True)
        full.authorize(user, task["store_id"])
        result = tasks.detail(db, task, user)
        if result.get("purchase"):
            result["purchase"]["changes"] = purchase.differences(db, task, request.state.duck_db_conn)
        return result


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


@router.get("/task-preview/{store}")
def preview(store: str, user: Identity, request: Request, scenario: Literal["simple", "team"] = "team"):
    """A fresh read-only investigation on the same sandbox as the dashboard."""
    from app.services.runtime import models, supervisor
    user.check(store)
    if user.mode == "full":
        raise HTTPException(403, "请从任务中心发起调查")
    goal = "近7天抖音成交、热销与库存" if scenario == "team" else "近7天抖音成交"
    spec = tasks.specification(Create(store_id=store, goal=goal))
    conn = request.state.duck_db_conn
    topics = spec["topics"]
    if len(topics) > 1:
        supervisor.delegate("supervisor", 0, topics)
    pairs = [supervisor.collect(conn, spec, topic) for topic in topics]
    runs = [r for _, r in pairs]
    # Concurrent previews must not overwrite another thread's active result.
    with conn.cursor() as verification:
        state, result = supervisor.report(verification, spec, [d for d, _ in pairs if d], runs)
    if len(topics) > 1:
        runs = [{"role":"supervisor", "state":state, "detail":{"label":"汇总核验"}}, *runs]
    return {"task_id":scenario, "goal":spec["goal"], "context":spec["context"], "state":state,
            "store_id":store, "actions":[], "result":result, "version":1, "last_seq":0,
            "engine":"rules", "limits":models.limits(spec),
            "usage":{"tools":len(topics), "models":0, "children":len(runs)-1},
            "runs":[{**r, "run_id":str(i), "parent_id":"0" if i else None} for i,r in enumerate(runs)]}


from app.services.harness.grants import Grant
from app.services.planning import purchase


class Consent(Grant):
    expected_version: int = Field(strict=True,ge=1)


class Decision(Payload):
    expected_version: int = Field(ge=1)
    version: int = Field(ge=1)
    plan: str
    action: Literal["save","submit","approve","return","cancel"]
    quantities: dict[str,Annotated[int,Field(ge=0,le=999999)]] = Field(default_factory=dict,max_length=200)
    note: str = Field(default="",max_length=300)


def purchase_command(tid,body,token,user,action,execute):
    with full.database() as db:
        task = full.task_row(db,tid,True)
        full.authorize(user,task["store_id"])
        review = action in ("approve","return")
        if (user.role!=("reviewer" if review else "operator") or
                not review and user.name!=task["owner_name"]):
            raise HTTPException(403,"无权执行此单据动作")
        def apply():
            if body.expected_version!=task["version"]:
                raise HTTPException(409,"任务已更新，请刷新")
            return execute(db,task)
        return tasks.command(db,user,task["store_id"],tid+"/"+action,token,body.model_dump(mode="json"),apply)


@router.post("/tasks/{tid}/grants", status_code=201)
def grant(tid:str,body:Consent,token:Token,user:Identity,request:Request):
    return purchase_command(tid,body,token,user,"grant",
        lambda db,t: purchase.grant(db,t,user,body,request.state.duck_db_conn))


@router.post("/tasks/{tid}/grants/{gid}/revoke")
def revoke(tid:str,gid:str,body:Change,token:Token,user:Identity):
    return purchase_command(tid,body,token,user,"revoke/"+gid,lambda db,t:purchase.revoke(db,t,gid))


@router.post("/tasks/{tid}/plan")
def decide(tid:str,body:Decision,token:Token,user:Identity,request:Request):
    return purchase_command(tid,body,token,user,body.action,
        lambda db,t: purchase.manual(db,t,user,body,request.state.duck_db_conn))


class Confirmation(Payload):
    expected_version: int = Field(ge=1)
    incoming: dict[str,Annotated[int,Field(ge=0,le=999999)]]
    arrival: dict[str,str]
    origin: str = Field(max_length=100)


@router.post("/tasks/{tid}/supply")
def supplement(tid:str,body:Confirmation,token:Token,user:Identity,request:Request):
    return purchase_command(tid,body,token,user,"supply",
        lambda db,t:purchase.supplement(db,t,user,body,request.state.duck_db_conn))
