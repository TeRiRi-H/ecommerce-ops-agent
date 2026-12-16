"""Task-linked purchasing. Only a human reviewer may approve a plan."""
from datetime import date, datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from app.services import full, supply, task_store as tasks
from app.services.planning import ledger
from app.services.planning.quote import quote, stock_rows


def review_source(job, result, conn):
    spec = job["spec"]
    rows = stock_rows(conn, job["store_id"])
    candidates = result.get("stock_review",{}).get("matched_ids")
    if spec["context"]["stock_review"] and candidates is None:
        raise HTTPException(409,"尚未核实热销范围")
    if candidates is not None:
        rows = [r for r in rows if r["商品ID"] in candidates]
        if len(rows)!=len(candidates):
            raise HTTPException(409,"候选库存已变更，请重新调查")
    selected = spec.get("skus")
    if selected:
        rows = [r for r in rows if r["商品ID"] in selected]
        if {r["商品ID"] for r in rows}!=set(selected):
            raise HTTPException(409,"指定商品未全部命中，请重新核对")
    return rows, quote(rows,spec["supply"])


def draft(db, job, result, rows, q):
    spec = job["spec"]
    result["quote"] = q
    if not rows:
        return "completed",{**result,"summary":"无命中商品，未创建补货单"}
    gap = q.get("gap") or "、".join(k for k,v in q["items"].items() if v.get("gap"))
    if gap:
        return "waiting_supply",{**result,"gap":"请补充采购资料 · "+gap}
    if spec["mode"]=="read_only" or not spec["draft"]:
        return "completed",result
    quantities = {k:v["suggested"] for k,v in q["items"].items()}
    if not any(quantities.values()):
        return "completed",{**result,"summary":"有效在途已覆盖需求，未创建空单"}
    if ledger.latest(db,job["store_id"]):
        return "partial",{**result,"gap":"已有未结单，请先处理原单。未覆盖人工数量。"}
    receipt = ledger.append(db,job["store_id"],None,job["owner_name"],"save",
                            rows,quantities,quote=q,task_id=job["task_id"],via="supervisor")
    result["plan"] = receipt
    return "waiting_submit",result


def current(db, task):
    plan = ledger.latest(db,task["store_id"])
    if not plan or plan["task_id"] != task["task_id"]:
        raise HTTPException(409,"关联单据不存在或已结束")
    return plan


def assert_fresh(db,task,plan,conn):
    from app.config import get_settings
    active = supply.current(db,task["store_id"],date.today().isoformat(),True)
    q = plan["quote"]
    if (q["version"] != active["version"] or q["as_of"]!=date.today().isoformat()
            or "supply" in get_settings().disabled_tools.split(",")):
        raise HTTPException(409,"采购批次、日期或工具已变化，请重新复核")
    rows = stock_rows(conn,task["store_id"])
    selected = [r for r in rows if r["商品ID"] in plan["quantities"]]
    if selected!=plan["snapshot"]:
        raise HTTPException(409,"库存、销量或日期已变化，请重新复核")


def invalidate(db, task):
    db.execute("UPDATE mandates SET revoked=true WHERE space=%s AND store_id=%s AND task_id=%s",full.key(task))


def grant(db, task, user, terms, conn):
    if task["spec"]["mode"]!="authorized" or task["state"]!="waiting_submit":
        raise HTTPException(409,"仅授权模式的待送审草稿可申请")
    plan = current(db,task)
    assert_fresh(db,task,plan,conn)
    if not terms.expires_at.tzinfo or terms.expires_at<=datetime.now(timezone.utc):
        raise HTTPException(422,"授权到期时间无效")
    if sorted(terms.skus)!=sorted(plan["quantities"]):
        raise HTTPException(422,"必须逐项授权本单全部商品")
    if plan["quote"]["source"]!="sandbox":
        raise HTTPException(409,"导入数据的税费与运费口径尚未确认，仅可人工送审")
    data = {**terms.model_dump(mode="json"),"actor":user.name,"version":plan["version"],
            "plan":plan["plan"],"batch":plan["quote"]["version"],"quantities":plan["quantities"]}
    invalidate(db,task)
    gid = uuid4().hex
    db.execute("INSERT INTO mandates VALUES(%s,%s,%s,%s,%s,%s,false)",
               (*full.key(task),gid,user.name,Jsonb(data)))
    tasks.transition(db,task,"queued",{**task["result"],"grant_id":gid,"gap":""})
    return {**tasks.receipt(task),"grant_id":gid}


def revoke(db, task, gid):
    if not db.execute("""UPDATE mandates SET revoked=true WHERE space=%s AND store_id=%s AND task_id=%s
            AND grant_id=%s AND NOT revoked RETURNING grant_id""",(*full.key(task),gid)).fetchone():
        raise HTTPException(409,"授权已撤销或不存在")
    if task["state"] in ("queued","running") and task["result"].get("grant_id")==gid:
        tasks.transition(db,task,"waiting_submit",{**task["result"],"gap":"已撤销，等待人工送审"})
    elif task["state"] not in tasks.TERMINAL:
        tasks.transition(db,task,task["state"],{**task["result"],"gap":"授权已撤销，原回执保留"})
    return tasks.receipt(task)


def manual(db,task,user,body,conn):
    plan = current(db,task)
    action = body.action
    review = action in ("approve","return")
    if task["state"]!=("waiting_approval" if review else "waiting_submit"):
        raise HTTPException(409,"任务状态已变化")
    ledger.guard(plan,plan["owner_name"],body,user.name)
    if review and (body.quantities or (action=="return" and not body.note.strip())):
        raise HTTPException(422,"审批不可改量，退回时必须填写原因")
    quantities = body.quantities if action=="save" else plan["quantities"]
    if action!="save" and body.quantities:
        raise HTTPException(422,"请先保存修改")
    if set(quantities)!=set(plan["quantities"]) or not any(quantities.values()):
        raise HTTPException(422,"请保留所有行且至少补一件")
    if action not in ("return","cancel"):
        assert_fresh(db,task,plan,conn)
    invalidate(db,task)
    receipt = ledger.append(db,task["store_id"],plan,user.name,action,plan["snapshot"],quantities,
                            body.note,plan["quote"],task["task_id"])
    from app.services.planning import receipts
    receipts.record(db,task,"human/"+str(receipt["version"]),receipt)
    state = {"save":"waiting_submit","submit":"waiting_approval","return":"waiting_submit",
             "approve":"queued","cancel":"cancelled"}[action]
    result = {**task["result"],"plan":receipt,"gap":""}
    if action=="approve":
        result["resume"]="review"
    tasks.transition(db,task,state,result)
    return {**tasks.receipt(task),"plan":receipt}


def describe(db,task,user):
    result = task["result"]
    if not result.get("plan"):
        return {}
    history = ledger.book(db,task["store_id"],result["plan"]["plan"])["events"]
    pending = task["state"]
    actions = []
    owner = task["owner_name"]==user.name and user.role=="operator"
    if owner and pending=="waiting_submit":
        actions = ["save","submit","cancel"]
        if task["spec"]["mode"]=="authorized" and history[0]["quote"]["source"]=="sandbox":
            actions.append("grant")
    if user.role=="reviewer" and pending=="waiting_approval" and task["owner_name"]!=user.name:
        actions = ["approve","return"]
    grant = db.execute("""SELECT grant_id,terms FROM mandates WHERE space=%s AND store_id=%s AND task_id=%s
        AND NOT revoked""",full.key(task)).fetchone()
    if owner and grant and pending not in tasks.TERMINAL:
        actions.append("revoke")
    return {"purchase":{"history":history,"actions":actions,"grant":grant,"owner":task["owner_name"]}}
