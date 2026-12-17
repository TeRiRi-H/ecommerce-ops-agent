"""Resume from committed plan receipts, never from model text."""
from datetime import date
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from app.services import full, task_store as tasks
from app.services.ecommerce_seed import init_ecommerce_sandbox
from app.services.harness.grants import evaluate
from app.services.planning import ledger, purchase, receipts
from app.services.runtime import models


def auto_submit(db, task, conn):
    result = task["result"]
    gid = result["grant_id"]
    receipt = receipts.lookup(db,task,"submit/"+gid)
    if receipt:
        return "waiting_approval",{**result,"plan":receipt}
    if not receipts.lookup(db,task,"draft"):
        raise HTTPException(409,"草稿回执缺失，暂停送审核对")
    plan = purchase.current(db,task)
    grant = db.execute("""SELECT * FROM mandates WHERE space=%s AND store_id=%s AND task_id=%s
                          AND grant_id=%s FOR UPDATE""",(*full.key(task),gid)).fetchone()
    if plan["version"]>1 and not receipts.lookup(db,task,"human/"+str(plan["version"])):
        raise HTTPException(409,"修订回执未核实，暂停送审")
    if not grant or plan["status"] not in ("draft","returned"):
        return "waiting_submit",{**result,"gap":"未确认送审回执，暂停并核对"}
    terms = grant["terms"]
    q = plan["quote"]
    purchase.assert_fresh(db,task,plan,conn)
    if (q["source"]!="sandbox" or terms["plan"]!=plan["plan"] or terms["batch"]!=q["version"]
            or terms["quantities"]!=plan["quantities"] or task["spec"]["mode"]!="authorized"):
        raise HTTPException(409,"授权范围已变化")
    rows, verified = purchase.review_source(task,result,conn)
    if rows!=plan["snapshot"] or verified!=q:
        raise HTTPException(409,verified.get("gap") or "采购数据变化，请复核")
    from app.services.knowledge.review import verify_submission
    verify_submission(db, task['store_id'], plan['quantities'], q)
    lines = []
    for sku,qty in plan["quantities"].items():
        item = q["items"][sku]
        if qty!=item["suggested"] or qty%item["pack"] or (qty and qty<item["minimum"]):
            raise HTTPException(409,"人工改量仅可人工送审")
        lines.append((sku,qty,item["price"]))
    issue,amount = evaluate(terms,lines,receipts.total(db,task),actor=task["owner_name"],
                            version=plan["version"],revoked=grant["revoked"])
    if issue:
        return "waiting_submit",{**result,"gap":issue}
    tasks.fenced(db,task)
    receipt = ledger.append(db,task["store_id"],plan,task["owner_name"],"submit",rows,
        plan["quantities"],"授权范围内送审",q,task["task_id"],via="supervisor")
    receipts.record(db,task,"submit/"+gid,receipt,amount)
    return "waiting_approval",{**result,"plan":receipt,"gap":"","spent":receipts.total(db,task)}


def recap(db,task,conn):
    result = task["result"]
    plan = result["plan"]
    events = ledger.book(db,task["store_id"],plan["plan"])["events"]
    approved = events[0]
    if (approved["task_id"]!=task["task_id"] or approved["version"]!=plan["version"]
            or approved["status"]!="approved" or not receipts.lookup(db,task,"human/"+str(plan["version"]))):
        raise HTTPException(409,"审批回执未核实")
    purchase.assert_fresh(db,task,approved,conn)
    return "completed",{**result,"summary":f"补货计划 {plan['plan']} 已由主管 {approved['actor']} 批准。"
                        "本次仅完成计划审批，未下采购单，未修改库存。"}


def resume(job):
    with init_ecommerce_sandbox(":memory:") as conn, full.database() as db:
        task = tasks.fenced(db,job)
        result = task["result"]
        review = result.get("resume")=="review"
        try:
            tasks.check_owner(db,task)
            state, data = recap(db,task,conn) if review else auto_submit(db,task,conn)
        except HTTPException as exc:
            state,data = ("partial" if review else "waiting_submit"),{**result,"gap":str(exc.detail)}
        except PermissionError:
            state,data = "waiting_submit" if not review else "partial",{**result,"gap":"委托权限已撤销"}
        tasks.fenced(db,job)
        previous = db.execute("""SELECT run_id FROM runs WHERE space=%s AND store_id=%s AND task_id=%s
            AND parent_id IS NULL ORDER BY started DESC LIMIT 1""",full.key(task)).fetchone()
        db.execute("""INSERT INTO runs(space,store_id,task_id,run_id,resume_of,role,state,detail)
            VALUES(%s,%s,%s,%s,%s,'supervisor',%s,%s)""",
            (*full.key(task),uuid4().hex,previous and previous["run_id"],"failed" if data.get("gap") else "completed",
             Jsonb({"label":"审批复盘" if review else "授权核验","gap":data.get("gap")})))
        tasks.transition(db,task,state,data)


def prepare(job, result):
    models.reserve(job,tools=1)
    with init_ecommerce_sandbox(":memory:",as_of=date.fromisoformat(job["spec"]["as_of"])) as conn:
        return purchase.review_source(job,result,conn)


def finalize(db, task, result, prepared):
    receipt = receipts.lookup(db,task,"draft")
    if receipt:
        return "waiting_submit",{**result,"plan":receipt}
    existing = db.execute("""SELECT plan FROM plans WHERE space=%s AND store_id=%s AND task_id=%s""",
                          full.key(task)).fetchone()
    if existing:
        return "partial",{**result,"gap":"已发现关联单据，回执待核对。禁止再次建单。"}
    state, result = purchase.draft(db,task,result,*prepared)
    if result.get("plan"):
        receipts.record(db,task,"draft",result["plan"])
    return state,result
