from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from uuid import uuid4

import pytest

from app import worker
from app.services import full, task_store as tasks
from app.services.planning import receipts
from app.services.runtime.supervisor import execute
from app.services.tasks import recovery


def send(c,h,path,body,role="operator",key=None):
    return c.post("/api/tasks"+path,headers={**h[role],"Idempotency-Key":key or uuid4().hex},json=body)


def start(c,h,mode="authorized"):
    body = {"goal":"近7天抖音热销库存，生成补货草稿并直接送审","store_id":"store_001","mode":mode,
            "skus":["P103"],"requested_actions":["investigate","create_draft","submit"]}
    r = send(c,h,"",body)
    assert r.status_code==202,r.text
    return "/"+r.json()["task_id"]


def get(c,h,path,who="operator"):
    return c.get("/api/tasks"+path,headers=h[who]).json()


def consent(task):
    return {"expected_version":task["version"],"max_units_per_sku":9999,"max_amount_cents":99999999,
            "action":"submit","currency":"CNY","skus":["P103"],
            "expires_at":(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}


def action(t,name,**kw):
    p = t["result"]["plan"]
    return {"expected_version":t["version"],"plan":p["plan"],"version":p["version"],"action":name,**kw}


def test_commit_loss_race_and_resume(full_client):
    c,h=full_client
    path=start(c,h)
    assert worker.once(execute)
    task=get(c,h,path)
    assert task["state"]=="waiting_submit",task["result"]
    assert set(task["purchase"]["history"][0]["quantities"])=={"P103"}
    assert send(c,h,path+"/grants",consent(task)).is_success
    with full.database() as db:
        job=tasks.claim(db)
    with pytest.raises(RuntimeError), full.database() as db:
        t=tasks.fenced(db,job)
        receipts.record(db,t,"test",{},300000)
        raise RuntimeError("precommit")
    with full.database() as db:
        assert receipts.total(db,job)==0
        db.execute("UPDATE tasks SET expires=now()-interval '10 seconds'")
    with ThreadPoolExecutor(2) as pool:
        outcomes=list(pool.map(lambda _:worker.once(execute),range(2)))
        assert sum(outcomes)==1
    pending=get(c,h,path)
    assert pending["state"]=="waiting_approval",pending["result"]
    with pytest.raises(InterruptedError):
        recovery.resume(job)
    with full.database() as db:
        receipts.deliver(db)
        assert receipts.deliver(db)==0
        assert receipts.total(db,job)==pending["purchase"]["history"][0]["quantities"]["P103"]*5000
    assert send(c,h,path+"/plan",action(pending,"approve")).status_code==403
    body=action(pending,"return",note="请重新核对")
    res=send(c,h,path+"/plan",body,"reviewer","same")
    assert res.is_success
    assert send(c,h,path+"/plan",body,"reviewer","same").json()==res.json()
    t=get(c,h,path)
    assert t["purchase"]["grant"] is None
    assert send(c,h,path+"/plan",action(t,"save",quantities={"P103":48})).is_success
    assert send(c,h,path+"/plan",action(get(c,h,path),"submit")).is_success
    t=get(c,h,path,"reviewer")
    assert send(c,h,path+"/plan",action(t,"approve"),"reviewer").is_success
    def forbidden(_):
        pytest.fail("approval replay called model")
    assert worker.once(forbidden)
    t=get(c,h,path)
    assert t["state"]=="completed" and "未下采购单" in t["result"]["summary"]
    assert len(t["purchase"]["history"])==6
    assert not worker.once(forbidden)


def test_modes_and_revocation(full_client):
    c,h=full_client
    for mode in ("read_only","collaborative","authorized"):
        path=start(c,h,mode)
        assert worker.once(execute)
        t=get(c,h,path)
        if mode=="read_only":
            assert "purchase" not in t and t["state"]=="completed"
            continue
        if mode=="collaborative":
            assert send(c,h,path+"/grants",consent(t)).status_code==409
            assert send(c,h,path+"/plan",action(t,"cancel")).is_success
        else:
            grant=send(c,h,path+"/grants",consent(t)).json()
            assert send(c,h,path+"/grants/"+grant["grant_id"]+"/revoke",
                        {"expected_version":grant["version"]}).is_success
            assert not worker.once(execute)
            assert get(c,h,path)["state"]=="waiting_submit"


def test_changed_source_rerun_and_existing_draft(full_client,monkeypatch):
    from app.services.planning import ledger, purchase
    c,h=full_client
    path=start(c,h)
    assert worker.once(execute)
    first=get(c,h,path)
    plan=first["result"]["plan"]
    with full.database() as db:
        task=full.task_row(db,first["task_id"])
        assert recovery.finalize(db,task,{},None)[1]["plan"]==plan
        assert receipts.lookup(db,task,"draft")==plan
    conflict=start(c,h)
    assert worker.once(execute)
    assert get(c,h,conflict)["state"]=="partial"
    with full.database() as db:
        assert ledger.latest(db,"store_001")["version"]==1
    assert send(c,h,path+"/plan",action(first,"submit")).is_success
    pending=get(c,h,path,"reviewer")
    monkeypatch.setattr(purchase,"stock_rows",lambda *_:[])
    assert "P103" in get(c,h,path,"reviewer")["purchase"]["changes"][0]
    assert send(c,h,path+"/plan",action(pending,"approve"),"reviewer").status_code==409
    assert send(c,h,path+"/plan",action(pending,"return",note="库存已变"),"reviewer").is_success
    assert get(c,h,path)["purchase"]["history"][1]["status"]=="pending"


def test_missing_receipt_and_failed_commit(full_client,monkeypatch):
    c,h=full_client
    path=start(c,h)
    assert worker.once(execute)
    t=get(c,h,path)
    assert send(c,h,path+"/grants",consent(t)).is_success
    with full.database() as db:
        job=tasks.claim(db)
    def interrupted(*args):
        raise RuntimeError("after debit before commit")
    with monkeypatch.context() as patch:
        patch.setattr(tasks,"transition",interrupted)
        with pytest.raises(RuntimeError):
            recovery.resume(job)
    with full.database() as db:
        assert receipts.total(db,job)==0
        assert db.execute("SELECT count(*) AS n FROM revisions_plan").fetchone()["n"]==1
        db.execute("UPDATE tasks SET expires=now()-interval '5 seconds'")
        db.execute("DELETE FROM plan_actions WHERE action_key='draft'")
    assert worker.once(execute)
    paused=get(c,h,path)
    assert paused["state"]=="waiting_submit" and "回执" in paused["result"]["gap"]
    assert len(paused["purchase"]["history"])==1
