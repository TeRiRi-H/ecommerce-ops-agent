"""Action receipts, budget debits and delivery records share the plan transaction."""
from psycopg.types.json import Jsonb

from app.services import full, task_store as tasks


def lookup(db, task, action):
    row = db.execute("""SELECT receipt FROM plan_actions WHERE space=%s AND store_id=%s
        AND task_id=%s AND action_key=%s""",(*full.key(task),action)).fetchone()
    return row and row["receipt"]


def record(db, task, action, receipt, spent=0):
    db.execute("INSERT INTO plan_actions VALUES(%s,%s,%s,%s,%s,%s)",
               (*full.key(task),action,Jsonb(receipt),spent))
    tasks.checkpoint(db,task,action,receipt)
    full.emit(db,task,"task.step",action=action,receipt=receipt,spent=spent)


def total(db, task):
    return int(db.execute("""SELECT coalesce(sum(spent),0) AS n FROM plan_actions
        WHERE space=%s AND store_id=%s AND task_id=%s""",full.key(task)).fetchone()["n"])


def deliver(db):
    events = db.execute("""SELECT d.plan,d.version,d.store_id,p.task_id FROM plan_delivery d
        JOIN plans p USING(space,store_id,plan)
        WHERE d.space=%s AND NOT d.sent ORDER BY d.plan,d.version
        LIMIT 50 FOR UPDATE OF d SKIP LOCKED""",(full.space(),)).fetchall()
    for event in events:
        # The task transition has already committed. Delivery wakes the consumer only.
        if event["task_id"]:
            db.execute("""UPDATE outbox SET sent=false WHERE space=%s AND store_id=%s AND task_id=%s
                AND version=(SELECT version FROM tasks WHERE space=%s AND task_id=%s AND state='queued')""",
                (full.space(),event["store_id"],event["task_id"],full.space(),event["task_id"]))
        db.execute("UPDATE plan_delivery SET sent=true WHERE space=%s AND store_id=%s AND plan=%s AND version=%s",
                   (full.space(),event["store_id"],event["plan"],event["version"]))
    return len(events)
