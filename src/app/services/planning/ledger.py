"""One open plan per store. All paths use the same revision and ownership rules."""
import json
import secrets
import sqlite3
from contextlib import closing

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from app.services import full

OPEN = {"draft", "pending", "returned"}
STATUS = {"save":"draft", "submit":"pending", "return":"returned", "approve":"approved", "cancel":"cancelled"}


def guard(active, owner, body, actor):
    if (body.plan, body.version) != ((active["plan"], active["version"]) if active else ("",0)):
        raise HTTPException(409,"补货单已发生变化，请刷新单据后重试")
    if body.action in ("approve","return"):
        if not active or active["status"] != "pending":
            raise HTTPException(409,"只有待审批单据可以复核")
        if active["actor"] == actor or owner == actor:
            raise HTTPException(403,"不能审批自己提交的单据")
    elif active:
        if active["status"] == "pending":
            raise HTTPException(409,"审批期间不能修改单据")
        if owner != actor:
            raise HTTPException(403,"只有创建人能修改补货单")
    elif body.action == "cancel":
        raise HTTPException(409,"没有可作废的草稿")


def scope(db, store):
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,13))", (full.space()+store,))
    return full.space(), store


def latest(db, store):
    return db.execute("""SELECT p.owner_name,p.task_id,r.* FROM plans p JOIN revisions_plan r
        USING(space,store_id,plan,version,status) WHERE space=%s AND store_id=%s
        AND status IN ('draft','pending','returned') FOR UPDATE""", scope(db,store)).fetchone()


def book(db, store, plan=""):
    recent = db.execute("""SELECT plan,status,created,task_id FROM plans JOIN revisions_plan
        USING(space,store_id,plan,version,status) WHERE space=%s AND store_id=%s
        ORDER BY created DESC""", (full.space(),store)).fetchall()
    if not plan:
        plan = next((p["plan"] for p in recent if p["status"] in OPEN), "")
    events = db.execute("""SELECT plan,revisions_plan.version,revisions_plan.status,created,actor,note,snapshot,quantities,quote,via,task_id
        FROM revisions_plan JOIN plans USING(space,store_id,plan)
        WHERE space=%s AND store_id=%s AND plan=%s ORDER BY version DESC""",
        (full.space(),store,plan)).fetchall()
    if plan and not events:
        raise HTTPException(404,"找不到该补货单")
    return {"recent":recent, "events":events}


def append(db, store, active, actor, action, rows, quantities, note="", quote=None, task_id=None,
           via="human", legacy=None):
    prefix = scope(db,store)
    status = STATUS[action]
    version = active["version"]+1 if active else 1
    if status in ("draft","pending") and db.execute("""SELECT 1 FROM revisions_plan WHERE space=%s AND store_id=%s
        AND status='approved' AND snapshot=%s AND quantities=%s""",
        (*prefix,Jsonb(rows),Jsonb(quantities))).fetchone():
        raise HTTPException(409,"相同库存快照和数量的补货单已通过，请勿重复提交")
    if not active:
        plan = legacy["plan"] if legacy else secrets.token_hex(6).upper()
        db.execute("INSERT INTO plans VALUES(%s,%s,%s,%s,%s,1,%s)", (*prefix,plan,actor,task_id,status))
    else:
        plan = active["plan"]
        if active["task_id"] != task_id or not db.execute("""UPDATE plans SET version=%s,status=%s
            WHERE space=%s AND store_id=%s AND plan=%s AND version=%s RETURNING plan""",
            (version,status,*prefix,plan,version-1)).fetchone():
            raise HTTPException(409,"单据来源或版本不匹配")
    key = *prefix,plan,version
    db.execute("""INSERT INTO revisions_plan VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
        coalesce(%s::timestamptz,clock_timestamp()),%s)""",
        (*key,status,actor,note,Jsonb(rows),Jsonb(quantities),Jsonb(quote) if quote else None,
         legacy["created"] if legacy else None,via))
    for sku,qty in quantities.items():
        db.execute("INSERT INTO plan_lines VALUES(%s,%s,%s,%s,%s,%s)", (*key,sku,qty))
    db.execute("INSERT INTO plan_delivery VALUES(%s,%s,%s,%s,%s)", (*key,bool(legacy)))
    return {"plan":plan, "version":version, "status":status}


def manual(db, store, user, body, rows):
    active = latest(db,store)
    if active and active["task_id"]:
        raise HTTPException(409,"该单关联调查任务，请从任务详情处理")
    guard(active,active and active["owner_name"],body,user.name)
    if body.action in ("save","submit"):
        if body.snapshot != rows:
            raise HTTPException(409,"库存或日期变化，请刷新")
        if set(body.quantities) != {r["商品ID"] for r in rows} or not any(body.quantities.values()):
            raise HTTPException(422,"请核对商品和数量")
        quantities = body.quantities
    else:
        if body.action=="approve" and rows!=active["snapshot"]:
            raise HTTPException(409,"库存变化，请退回复核")
        rows,quantities = active["snapshot"],active["quantities"]
    return append(db,store,active,user.name,body.action,rows,quantities,body.note)


def import_legacy(db, path, store, source_space="accounts"):
    """Offline migration from an explicitly selected accounts database. Never copy demo sessions."""
    if source_space not in ("accounts","full"):
        raise ValueError("仅可迁移账号空间")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as old:
        old.row_factory = sqlite3.Row
        for r in old.execute("""SELECT * FROM plan_events WHERE space=? AND store=? ORDER BY seq""",(source_space,store)):
            prior = db.execute("""SELECT * FROM revisions_plan WHERE space=%s AND store_id=%s AND plan=%s
                AND version=%s""",(*scope(db,store),r["plan"],r["version"])).fetchone()
            rows,qty = json.loads(r["snapshot"]),json.loads(r["quantities"])
            if prior:
                if (prior["snapshot"]!=rows or prior["quantities"]!=qty or
                        any(prior[k]!=r[k] for k in ("actor","status","note"))):
                    raise HTTPException(409,"迁移冲突")
                continue
            current = latest(db,store)
            if (not current and r["version"]!=1 or current and
                    (r["plan"]!=current["plan"] or r["version"]!=current["version"]+1)):
                raise HTTPException(409,"历史版本不连续或已有未结单")
            action = next(k for k,v in STATUS.items() if v==r["status"])
            append(db,store,current,r["actor"],action,rows,qty,r["note"],legacy=r,via="migration")
