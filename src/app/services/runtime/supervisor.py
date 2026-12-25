"""One supervisor. Up to three independent, read-only tool proposals."""
from app.infrastructure import telemetry
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.services import full, skill_catalog, task_store as tasks
from app.services.dialogue import Context, LABELS
from app.services.ecommerce_seed import init_ecommerce_sandbox
from app.services.runtime import models
from app.services.tool_agent import TOOLS, _conclusion, arguments, execute_tool, validate


def delegate(role, depth, topics):
    if role != "supervisor" or depth != 0 or len(topics) > 3:
        raise PermissionError("禁止继续委派")
    return topics


def begin(job, role, parent=None):
    rid = uuid4().hex
    started_at = datetime.now(timezone.utc).isoformat()
    with full.database() as db:
        task = tasks.fenced(db, job)
        tasks.check_owner(db, task)
        old = db.execute("""SELECT run_id FROM runs WHERE space=%s AND store_id=%s AND task_id=%s
            AND role=%s AND state='interrupted' ORDER BY started DESC LIMIT 1""",
            (*full.key(task), role)).fetchone()
        db.execute("""INSERT INTO runs(space,store_id,task_id,run_id,parent_id,resume_of,role,state,detail)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'running',%s)""",
            (*full.key(task), rid, parent, old and old["run_id"], role, Jsonb({"started_at": started_at})))
        full.emit(db, task, "task.step", run_id=rid, role=role, state="running")
    return rid


def finish(job, rid, state, detail, evidence=None):
    ended_at = datetime.now(timezone.utc).isoformat()
    with full.database() as db:
        task = tasks.fenced(db, job)
        tasks.check_owner(db, task)
        prior = db.execute("""SELECT detail, started FROM runs WHERE space=%s AND store_id=%s
            AND task_id=%s AND run_id=%s""", (*full.key(task), rid)).fetchone()
        started_at = (prior["detail"] or {}).get("started_at") if prior else None
        if not started_at and prior and prior["started"]:
            s_dt = prior["started"]
            started_at = (s_dt if s_dt.tzinfo else s_dt.replace(tzinfo=timezone.utc)).isoformat()
        active_ms = None
        if started_at:
            s_dt = datetime.fromisoformat(started_at)
            e_dt = datetime.fromisoformat(ended_at)
            active_ms = max(0, int((e_dt - s_dt).total_seconds() * 1000))
        merged = {**detail, **({"started_at": started_at} if started_at else {}),
                  "ended_at": ended_at, **({"active_ms": active_ms} if active_ms is not None else {})}
        db.execute("""UPDATE runs SET state=%s,detail=%s WHERE space=%s AND store_id=%s
            AND task_id=%s AND run_id=%s""", (state, Jsonb(merged), *full.key(task), rid))
        if evidence:
            tasks.checkpoint(db, task, evidence["name"], evidence)
        full.emit(db, task, "task.step", run_id=rid, state=state)


def collect(conn, spec, name, job=None, parent=None):
    with telemetry.span("agent.collect", spec.get("traceparent")):
        return _collect(conn, spec, name, job, parent)


def _collect(conn, spec, name, job, parent):
    ctx = Context(**spec["context"])
    skill = next(s for s in spec["skills"] if name in s["tools"])
    direct = len(spec["topics"]) == 1
    role = "supervisor" if direct else skill["role"]
    rid = begin(job, role, parent) if job and not direct else parent
    detail = {"tool": name, "label": LABELS[name], "skill": skill["id"], "version": skill["version"]}
    result = None
    try:
        skill_catalog.allow(skill, role, name, direct=direct)
        args = arguments(name, ctx)
        if job and spec["binding"]["engine"] == "pi":
            proposal = models.propose(job, role, {
                "run_id": rid, "system": skill["text"] + "仅调用一次指定工具，严格复用给定参数。",
                "question": json.dumps({name: args}, ensure_ascii=False),
                "tools": [t["function"] for t in TOOLS if t["function"]["name"] == name]})
            if proposal.get("name") != name or proposal.get("args") != args:
                raise models.Stop("工具提议与调查条件不符")
            args = proposal["args"]
        args = validate(name, json.dumps(args), ctx)
        skill_catalog.allow(skill, role, name, direct=direct)
        if job:
            models.reserve(job, tools=1, seconds=5)
        with conn.cursor() as cur:
            data = execute_tool(cur, ctx.store_id, name, args)
        if not data["ok"]:
            raise models.Stop("取数未通过核验")
        # The checkpoint only contains evidence required for final verification.
        rows = data["trace"][0]["rows"] if name in ("inventory", "products") else []
        result = {**data, "trace": [{"rows": rows}]}
        detail["rows"] = len(data["trace"][0]["rows"])
    except (PermissionError, models.Stop) as exc:
        detail["gap"] = str(exc)
    except Exception:
        detail["gap"] = "只读查询失败，请检查条件"
    status = "completed" if result else "failed"
    if job and not direct:
        finish(job, rid, status, detail, result)
    return result, {"role": role, "state": status, "detail": detail}


def report(conn, spec, outputs, runs):
    summary = {}
    answer, gap = _conclusion(conn, Context(**spec["context"]), spec["topics"], outputs, summary)
    failures = [r["detail"]["gap"] for r in runs if r["detail"].get("gap")]
    state = ("partial" if outputs else "failed") if gap or failures else "completed"
    return state, {"answer": answer, "gap": " · ".join(filter(None, [gap, *failures])), **summary}


def execute(job):
    spec = job["spec"]
    topics = spec["topics"]
    root = begin(job, "supervisor")
    try:
        with full.database() as db:
            saved = {r["step"]: r["evidence"] for r in db.execute("""SELECT * FROM checkpoints
                WHERE space=%s AND store_id=%s AND task_id=%s""", full.key(job))}
        pending = [t for t in topics if t not in saved]
        if len(topics) > 1 and pending:
            delegate("supervisor", 0, pending)
            if spec["binding"]["engine"] == "pi":
                plan = models.propose(job, "supervisor", {
                    "run_id": root, "system": spec["skills"][0]["text"]+"调用 delegate，原样传递清单。",
                    "question": json.dumps(pending), "tools": [{"name": "delegate", "description": "只读委派",
                    "parameters": {"type":"object", "properties":{"steps":{"type":"array",
                        "items":{"type":"string","enum":pending}}}, "required":["steps"]}}]})
                if plan.get("name") != "delegate" or plan.get("args") != {"steps": pending}:
                    raise models.Stop("委派清单未通过核验")
            models.reserve(job, children=len(pending))
        with init_ecommerce_sandbox(":memory:", as_of=date.fromisoformat(spec["as_of"])) as conn:
            with ThreadPoolExecutor(max_workers=3) as pool:
                pairs = list(pool.map(lambda t: collect(conn, spec, t, job, root), pending))
            outputs = [saved[t] for t in topics if t in saved] + [d for d, _ in pairs if d]
            runs = [r for _, r in pairs]
            state, result = report(conn, spec, outputs, runs)
        detail = runs[0]["detail"] if len(topics) == 1 and runs else {"label": "汇总核验"}
        finish(job, root, state, detail, outputs[0] if len(topics)==1 and outputs else None)
        return state, result
    except (PermissionError, models.Stop) as exc:
        finish(job, root, "failed", {"gap": str(exc)})
        return "failed", {"gap": str(exc)}
