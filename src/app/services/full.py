"""Full uses a separate PostgreSQL namespace. No fallback to demo identities."""
import argparse
import hmac
import re
import secrets
from contextlib import contextmanager
from getpass import getpass

import psycopg
from fastapi import HTTPException
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import get_settings
from app.services.evaluation.schema import DDL as EVAL_DDL
from app.services.improvement.schema import DDL as RSI_DDL
from app.services.knowledge.memory_schema import DDL as MEMORY_DDL
from app.services.knowledge.parts_schema import DDL as PARTS_DDL
from app.services.knowledge.window_schema import DDL as WINDOW_DDL
from app.services.knowledge.schema import DDL as KNOWLEDGE_DDL
from app.infrastructure.event_schema import DDL as EVENT_DDL
from app.services.supply_schema import DDL as SUPPLY_DDL
from app.services.planning.plan_schema import DDL as PLAN_DDL

CAPABILITIES = {
    "operator": {"read", "create", "control"},
    "reviewer": {"read", "review_memory"},
    "maintainer": {"read", "inspect", "configure", "evaluate", "propose_improvement"},
    "publisher": {"read", "inspect", "publish_improvement"},
    "admin": {
        "read", "review_memory", "create", "control", "inspect", "configure",
        "evaluate", "propose_improvement", "publish_improvement",
    },
}


@contextmanager
def database():
    cfg = get_settings()
    if not cfg.full_dsn:
        raise HTTPException(403, "持久任务仅限 Full 账号")
    with psycopg.connect(cfg.full_dsn, row_factory=dict_row, connect_timeout=5) as db:
        db.execute(sql.SQL("SET LOCAL search_path TO {},pg_catalog").format(sql.Identifier(cfg.full_schema)))
        yield db


# All dependent records reference the same space, shop and task.
KEY = "space text, store_id text, task_id text"
FK = "FOREIGN KEY(space,store_id,task_id) REFERENCES tasks(space,store_id,task_id)"
DDL = f"""
CREATE TABLE identities (
 space text, name text, salt bytea NOT NULL, hash bytea NOT NULL,
 role text NOT NULL, stores text[] NOT NULL, PRIMARY KEY(space,name)
);
CREATE TABLE auth_sessions (
 space text, name text, digest bytea PRIMARY KEY, expires timestamptz NOT NULL,
 FOREIGN KEY(space,name) REFERENCES identities
);
CREATE TABLE budgets (
 space text, store_id text, budget_id text, usage jsonb NOT NULL,
 PRIMARY KEY(space,store_id,budget_id)
);
CREATE TABLE tasks (
 {KEY}, owner_name text NOT NULL, state text NOT NULL, version int DEFAULT 1,
 last_seq bigint DEFAULT 0, spec jsonb NOT NULL, budget_id text NOT NULL,
 result jsonb NOT NULL DEFAULT '{{}}', lease text, expires timestamptz,
 created timestamptz DEFAULT now(), retry_of text,
 PRIMARY KEY(space,store_id,task_id), UNIQUE(space,task_id),
 FOREIGN KEY(space,store_id,budget_id) REFERENCES budgets,
 FOREIGN KEY(space,store_id,retry_of) REFERENCES tasks,
 FOREIGN KEY(space,owner_name) REFERENCES identities
);
CREATE INDEX task_feed ON tasks(space,store_id,created DESC);
CREATE TABLE runs (
 {KEY}, run_id text, parent_id text, resume_of text, role text NOT NULL,
 state text NOT NULL, detail jsonb NOT NULL DEFAULT '{{}}', started timestamptz DEFAULT now(),
 PRIMARY KEY(space,store_id,task_id,run_id), {FK},
 FOREIGN KEY(space,store_id,task_id,parent_id) REFERENCES runs,
 FOREIGN KEY(space,store_id,task_id,resume_of) REFERENCES runs
);
CREATE TABLE events (
 {KEY}, seq bigint, kind text NOT NULL, payload jsonb NOT NULL, created timestamptz DEFAULT now(),
 PRIMARY KEY(space,store_id,task_id,seq), {FK}
);
CREATE TABLE checkpoints (
 {KEY}, step text, evidence jsonb NOT NULL, PRIMARY KEY(space,store_id,task_id,step), {FK}
);
CREATE TABLE outbox (
 {KEY}, version int, sent boolean DEFAULT false,
 PRIMARY KEY(space,store_id,task_id,version), {FK}
);
CREATE TABLE receipts (
 space text, store_id text, actor text, action text, key text, digest text NOT NULL, response jsonb NOT NULL,
 PRIMARY KEY(space,store_id,actor,action,key)
);
CREATE TABLE bindings (
 space text, store_id text, version int, config jsonb NOT NULL,
 PRIMARY KEY(space,store_id,version)
);
"""

MIGRATIONS = [DDL, SUPPLY_DDL, PLAN_DDL, EVENT_DDL, KNOWLEDGE_DDL, WINDOW_DDL, PARTS_DDL, MEMORY_DDL, EVAL_DDL, RSI_DDL]


def migrate():
    with database() as db:
        db.execute("SELECT pg_advisory_xact_lock(7881091)")
        db.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(get_settings().full_schema)))
        db.execute("CREATE TABLE IF NOT EXISTS revisions (version int PRIMARY KEY)")
        current = db.execute("SELECT coalesce(max(version),0) AS v FROM revisions").fetchone()["v"]
        if current > len(MIGRATIONS):
            raise RuntimeError("Full 数据版本较新，停止启动")
        for version, script in enumerate(MIGRATIONS, 1):
            if version > current:
                db.execute(script)
                db.execute("INSERT INTO revisions VALUES (%s)", (version,))


def space():
    return get_settings().full_space


def provision(name, password, role, stores):
    from app.services.accounts import STORE_IDS, password_hash

    if (not re.fullmatch(r"[\w.-]{1,32}", name) or len(password) < 12 or role not in CAPABILITIES
            or not stores or not set(stores) <= set(STORE_IDS)):
        raise ValueError("请检查账号、密码长度、角色和店铺")
    salt = secrets.token_bytes(16)
    with database() as db:
        db.execute("INSERT INTO identities VALUES (%s,%s,%s,%s,%s,%s)",
                   (space(), name, salt, password_hash(password, salt), role, stores))


def login(name, password):
    from app.services.accounts import digest, password_hash

    with database() as db:
        row = db.execute("SELECT * FROM identities WHERE space=%s AND name=%s", (space(), name)).fetchone()
        actual = password_hash(password, row["salt"] if row else bytes(16))
        if not row or not hmac.compare_digest(actual, row["hash"]):
            raise HTTPException(401, "账号或密码错误")
        token = secrets.token_urlsafe(32)
        db.execute("DELETE FROM auth_sessions WHERE expires<=now()")
        db.execute("INSERT INTO auth_sessions VALUES (%s,%s,%s,now()+interval '8 hours')",
                   (space(), name, digest(token)))
        return {"token": token}


def identity(token):
    from app.services.accounts import User

    with database() as db:
        row = db.execute("""SELECT i.* FROM identities i JOIN auth_sessions USING(space,name)
            WHERE space=%s AND digest=%s AND expires>now()""", (space(), token)).fetchone()
        if not row or not row["stores"] or row["role"] not in CAPABILITIES:
            raise HTTPException(401, "请登录工作台")
        return User("full", row["name"], row["role"], tuple(row["stores"]))


def authorize(user, store, capability="read", task=None):
    user.check(store)
    if user.mode != "full" or capability not in CAPABILITIES.get(user.role, ()):
        raise HTTPException(403, "当前身份没有该权限")
    if task and capability == "control" and task["owner_name"] != user.name and user.role != "admin":
        raise HTTPException(403, "只能操作本人发起的任务")


def task_row(db, task_id, lock=False):
    row = db.execute("SELECT * FROM tasks WHERE space=%s AND task_id=%s" +
                     (" FOR UPDATE" if lock else ""), (space(), task_id)).fetchone()
    if not row:
        raise HTTPException(404, "任务不存在")
    return row


def key(task):
    return task["space"], task["store_id"], task["task_id"]


def emit(db, task, kind, **payload):
    seq = db.execute("""UPDATE tasks SET last_seq=last_seq+1 WHERE space=%s AND store_id=%s
                     AND task_id=%s RETURNING last_seq""", key(task)).fetchone()["last_seq"]
    task["last_seq"] = seq
    db.execute("INSERT INTO events(space,store_id,task_id,seq,kind,payload) VALUES (%s,%s,%s,%s,%s,%s)",
               (*key(task), seq, kind, Jsonb(payload)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="初始化 Full 库并创建账号")
    parser.add_argument("name")
    parser.add_argument("role", choices=CAPABILITIES)
    parser.add_argument("stores", nargs="+")
    args = parser.parse_args()
    migrate()
    provision(args.name, getpass("密码（至少 12 位） "), args.role, args.stores)
