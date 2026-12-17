"""Transactional task commands, cursor reads and fenced leases."""
from app.infrastructure import telemetry
import hashlib
import json
import re
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from app.services import full, skill_catalog
from app.services.dialogue import LABELS, resolve

TERMINAL = {"completed", "failed", "partial", "cancelled"}
FIELDS = ("store_id", "task_id", "state", "version", "last_seq", "retry_of", "created")


def summary(t):
    return {**{k: t[k] for k in FIELDS}, "goal": t["spec"]["goal"]}


def command(db, user, store, action, token, body, apply):
    args = full.space(), store, user.name, action, token
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (json.dumps(args),))
    prev = db.execute("""SELECT * FROM receipts WHERE space=%s AND store_id=%s
        AND actor=%s AND action=%s AND key=%s""", args).fetchone()
    if prev:
        if prev["digest"] != digest:
            raise HTTPException(409, "相同命令标识对应不同内容")
        return prev["response"]
    result = apply()
    db.execute("INSERT INTO receipts VALUES (%s,%s,%s,%s,%s,%s,%s)", (*args, digest, Jsonb(result)))
    return result


def specification(body):
    store = body.store_id
    if (any(s != store for s in re.findall(r"store_\d+", body.goal.lower()))
            or re.search(r"跨店|所有店|全部店|\b(select|update|delete|insert|drop)\b", body.goal, re.I)):
        raise HTTPException(422, "仅接受当前店铺的只读经营目标")
    state, topics = resolve(body.goal, store, None)
    if "products" in topics and "inventory" in topics:
        state.stock_review = True
    if not topics:
        raise HTTPException(422, "请指定成交、归因、热销或库存等调查目标")
    if "products" in topics and re.search("成交|销售额|gmv", body.goal, re.I) and "diagnose" not in topics:
        topics.insert(0, "sales")
    if len(topics) > 3:
        raise HTTPException(422, "请缩小调查范围")
    for field, value in body.scope.model_dump(exclude_none=True).items():
        setattr(state, field, value)
        if state.pending == field:
            state.pending = None
    if ("diagnose" in topics and state.period not in (None, "近7天") or
            "daily" in topics and state.period not in (None, "今天", "昨天")):
        raise HTTPException(422, "请核对时间范围")
    if not state.period and not state.pending:
        state.pending = "period"
    # Store a canonical objective only. Never persist arbitrary user text.
    draft = "create_draft" in body.requested_actions and body.mode != "read_only"
    if (draft or body.skus) and "inventory" not in topics:
        raise HTTPException(422,"补货委托需包含库存调查")
    from app.services.ecommerce_seed import _STORE_PRODUCTS
    if len(set(body.skus))!=len(body.skus) or set(body.skus)-{r[0] for r in _STORE_PRODUCTS[store]}:
        raise HTTPException(422,"请核对本店 SKU，不能重复")
    return {"goal": " · ".join(LABELS[t] for t in topics), "topics": topics,
            "draft":draft, "mode":body.mode, "skus":body.skus,
            "context": state.model_dump(), "skills": skill_catalog.pin(topics)}


def transition(db, task, state, result=None):
    task.update(state=state, result=result or {}, version=task["version"] + 1)
    db.execute("""UPDATE tasks SET state=%s,version=%s,result=%s,spec=%s,lease=NULL,expires=NULL
        WHERE space=%s AND store_id=%s AND task_id=%s""",
               (state, task["version"], Jsonb(task["result"]), Jsonb(task["spec"]), *full.key(task)))
    if state in TERMINAL:
        db.execute("""UPDATE runs SET state=%s WHERE space=%s AND store_id=%s AND task_id=%s
                AND state='running'""", (state, *full.key(task)))
    announce(db, task)


def announce(db, task):
    state = task["state"]
    full.emit(db, task, "task.end" if state in TERMINAL else "task.state",
              state=state, version=task["version"])
    if state == "queued":
        db.execute("INSERT INTO outbox VALUES (%s,%s,%s,%s,false)", (*full.key(task), task["version"]))
    if state == "waiting_input":
        checkpoint(db, task, "pending", {"field": task["spec"]["context"]["pending"]})


def checkpoint(db, task, step, data):
    db.execute("""INSERT INTO checkpoints VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT (space,store_id,task_id,step) DO UPDATE SET evidence=excluded.evidence""",
               (*full.key(task), step, Jsonb(data)))


def receipt(task):
    return {k: task[k] for k in ("task_id", "state", "version", "last_seq")}


def create(db, user, store, spec, previous=None):
    spec['traceparent'] = telemetry.parent()
    tid = uuid4().hex
    budget = previous["budget_id"] if previous else tid
    if not previous:
        from datetime import date
        from app.services.runtime.models import snapshot
        from app.services.supply import current
        spec.update(binding=snapshot(db, store), as_of=date.today().isoformat())
        if "inventory" in spec["topics"]:
            spec["supply"] = current(db, store, spec["as_of"])
        db.execute("INSERT INTO budgets VALUES (%s,%s,%s,'{}')", (full.space(), store, tid))
    task = db.execute("""INSERT INTO tasks(space,store_id,task_id,owner_name,state,spec,budget_id,retry_of)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""", (
            full.space(), store, tid, user.name, "waiting_input" if spec["context"]["pending"] else "queued",
            Jsonb(spec), budget, previous and previous["task_id"])).fetchone()
    announce(db, task)
    return receipt(task)


def control(db, task, user, action, body):
    if body.expected_version != task["version"]:
        raise HTTPException(409, "任务版本已变更，请刷新")
    state = task["state"]
    if task["result"].get("plan"):
        raise HTTPException(409,"请在关联单据中处理")
    if action == "retry" and state in ("partial", "failed", "cancelled"):
        if db.execute("SELECT 1 FROM tasks WHERE space=%s AND retry_of=%s",
                      (full.space(), task["task_id"])).fetchone():
            raise HTTPException(409, "该任务已有重试记录")
        return create(db, user, task["store_id"], task["spec"], task)
    if action == "cancel" and state not in TERMINAL:
        transition(db, task, "cancelled")
    elif action == "inputs" and state == "waiting_input":
        ctx = task["spec"]["context"]
        value = getattr(body, ctx["pending"], None)
        if not value:
            raise HTTPException(422, "需要补充指定条件")
        if ctx["pending"] == "period" and (
                ctx["topic"] == "diagnose" and value != "近7天" or
                ctx["topic"] == "daily" and value not in ("今天", "昨天")):
            raise HTTPException(422, "请核对时间范围")
        ctx[ctx["pending"]] = value
        ctx["pending"] = None if ctx["period"] else "period"
        transition(db, task, "queued" if ctx["period"] else "waiting_input")
    else:
        raise HTTPException(409, "当前状态不支持此操作")
    return receipt(task)


def detail(db, task, user):
    spec = task["spec"]
    actions = []
    if user.role == "admin" or user.role == "operator" and user.name == task["owner_name"]:
        if task["state"] not in TERMINAL:
            actions.append("cancel")
        if task["state"]=="waiting_supply" and user.name==task["owner_name"] and user.role=="operator":
            actions.append("supply")
        if task["state"] == "waiting_input":
            actions.append("inputs")
        if task["state"] in ("failed", "partial", "cancelled"):
            actions.append("retry")
    from app.services.runtime import models
    runs = db.execute("""SELECT run_id,parent_id,resume_of,role,state,detail FROM runs
        WHERE space=%s AND store_id=%s AND task_id=%s ORDER BY started""", full.key(task)).fetchall()
    usage = models.ledger(db, task)
    if user.role not in ("maintainer", "admin"):
        usage["attempts"] = [{k: item[k] for k in ("role","actual","requested","switch","error","attempt")}
                             for item in usage.get("attempts", [])]
    from app.services.planning.purchase import describe
    extra = describe(db,task,user)
    if extra:
        actions = []
    return {**summary(task), **extra, "mode":spec.get("mode","read_only"), "context": spec["context"], "actions": actions, "result": task["result"],
            "runs": runs, "usage": usage, "limits": models.limits(spec), "engine": spec["binding"]["engine"],
            "binding_version": spec["binding"]["version"]}


def claim(db):
    task = db.execute("""SELECT * FROM tasks WHERE space=%s AND
        (state='queued' OR (state='running' AND expires<now()))
        ORDER BY created LIMIT 1 FOR UPDATE SKIP LOCKED""", (full.space(),)).fetchone()
    if not task:
        return None
    if task["state"] == "running":
        db.execute("""UPDATE runs SET state='interrupted' WHERE space=%s AND store_id=%s
                   AND task_id=%s AND state='running'""", full.key(task))
    task = db.execute("""UPDATE tasks SET lease=%s, expires=now()+interval '90 seconds',
        state='running',version=version+1 WHERE space=%s AND store_id=%s AND task_id=%s RETURNING *""",
                      (uuid4().hex, *full.key(task))).fetchone()
    announce(db, task)
    return task


def fenced(db, job):
    task = full.task_row(db, job["task_id"], True)
    if (task["state"] != "running" or task["lease"] != job["lease"]
            or not db.execute("SELECT clock_timestamp()<%s AS live", (task["expires"],)).fetchone()["live"]):
        raise InterruptedError("领取已失效")
    db.execute("""UPDATE tasks SET expires=now()+interval '90 seconds'
        WHERE space=%s AND store_id=%s AND task_id=%s""", full.key(task))
    return task


def check_owner(db, task):
    row = db.execute("""SELECT role, stores FROM identities WHERE space=%s AND name=%s FOR SHARE""",
                     (task["space"], task["owner_name"])).fetchone()
    roles = ("operator",) if task["spec"].get("draft") else ("admin","operator")
    if not row or task["store_id"] not in row["stores"] or row["role"] not in roles:
        raise PermissionError("委托权限已撤销")


def task_memory(db, store: str, task_id: str) -> dict:
    """Only canonical goals and evidence references. Never inject old stock or quantities."""
    scope = full.space(), store
    working = None
    if task_id:
        task = full.task_row(db, task_id)
        if task["store_id"] != store:
            raise HTTPException(404, "任务不存在")
        if task["state"] not in TERMINAL:
            steps = db.execute("""SELECT step FROM checkpoints WHERE space=%s AND store_id=%s
                AND task_id=%s ORDER BY step""", (*scope,task_id)).fetchall()
            working = {**summary(task), "steps": [r["step"] for r in steps]}
    history = db.execute("""SELECT task_id,version,state,created,spec->>'goal' goal,last_seq
        FROM tasks WHERE space=%s AND store_id=%s AND state IN ('completed','partial')
        ORDER BY created DESC LIMIT 5""", scope).fetchall()
    return {"working": working, "history": history}
