"""Local workbench accounts and short-lived opaque sessions. No model credentials here."""
import argparse
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from getpass import getpass
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.config import get_settings
from app.services.ecommerce_seed import STORES

STORE_IDS = tuple(s["store_id"] for s in STORES)
DEMO = {"operator": "演示运营", "reviewer": "演示主管"}


def connect(path: str):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    return db


def initialize(path: str):
    Path(path).parent.mkdir(exist_ok=True, parents=True)
    with closing(connect(path)) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts (
            name TEXT PRIMARY KEY, salt BLOB NOT NULL, password_hash BLOB NOT NULL,
            role TEXT NOT NULL, stores TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            digest BLOB PRIMARY KEY, name TEXT NOT NULL, expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS plan_events (
            seq INTEGER PRIMARY KEY, space TEXT NOT NULL, store TEXT NOT NULL,
            plan TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL,
            actor TEXT NOT NULL, note TEXT NOT NULL, snapshot TEXT NOT NULL,
            quantities TEXT NOT NULL, created TEXT NOT NULL,
            UNIQUE(plan,version)
        );
        CREATE INDEX IF NOT EXISTS event_scope ON plan_events(space,store,seq);
        """)


def password_hash(password: str, salt: bytes):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64*1024*1024)


def provision(path: str, name: str, password: str, role: str, stores: list[str]):
    if not re.fullmatch(r"[\w.-]{1,32}", name) or len(password) < 12:
        raise ValueError("账号用 1–32 位文字、数字、点、下划线或短横线，密码至少 12 位。")
    if role not in DEMO or not stores or not set(stores) <= set(STORE_IDS):
        raise ValueError("无效角色或店铺")
    initialize(path)
    salt = secrets.token_bytes(16)
    with closing(connect(path)) as db, db:
        db.execute("INSERT INTO accounts VALUES (?,?,?,?,?)",
                   (name, salt, password_hash(password, salt), role, json.dumps(stores)))


def digest(token: str):
    return hashlib.sha256(token.encode()).digest()


def login(name: str, password: str):
    if get_settings().full_dsn:
        from app.services import full
        return full.login(name, password)
    with closing(connect(get_settings().workbench_db)) as db, db:
        account = db.execute("SELECT * FROM accounts WHERE name=?", (name,)).fetchone()
        actual = password_hash(password, account["salt"] if account else bytes(16))
        if not account or not hmac.compare_digest(actual, account["password_hash"]):
            raise HTTPException(401, "账号或密码错误")
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        db.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(token), name, now + 8 * 3600))
        return {"token": token}


@dataclass(frozen=True)
class User:
    mode: str
    name: str
    role: str
    stores: tuple[str, ...]

    def check(self, store: str):
        if store not in self.stores:
            raise HTTPException(403, "当前账号无权访问该店铺")


def session_id(request: Request):
    header = request.headers.get("authorization", "")
    return digest(header[7:] if header.startswith("Bearer ") else "")


def current_user(request: Request):
    cfg = get_settings()
    if cfg.full_dsn:
        from app.services.full import identity
        return identity(session_id(request))
    with closing(connect(cfg.workbench_db)) as db:
        if cfg.workbench_mode == "accounts" or db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
            row = db.execute("""SELECT a.* FROM accounts a JOIN sessions s ON a.name=s.name
                                WHERE s.digest=? AND s.expires>?""", (session_id(request), time.time())).fetchone()
            if not row:
                raise HTTPException(401, "请登录工作台")
            return User("accounts", row["name"], row["role"], tuple(json.loads(row["stores"])))
    if cfg.is_production:
        return User("preview", "访客", "viewer", STORE_IDS)
    role = request.headers.get("x-demo-role", "operator")
    if role not in DEMO:
        raise HTTPException(403, "未知演示角色")
    return User("demo", DEMO[role], role, STORE_IDS)


Identity = Annotated[User, Depends(current_user)]


def logout(request: Request):
    if get_settings().full_dsn:
        from app.services.full import database, space
        with database() as db:
            db.execute("DELETE FROM auth_sessions WHERE space=%s AND digest=%s", (space(), session_id(request)))
        return {"ok": True}
    with closing(connect(get_settings().workbench_db)) as db, db:
        db.execute("DELETE FROM sessions WHERE digest=?", (session_id(request),))
    return {"ok": True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="创建工作台账号，首个账号将关闭演示入口。")
    parser.add_argument("name")
    parser.add_argument("role", choices=DEMO)
    parser.add_argument("stores", nargs="+", choices=STORE_IDS)
    args = parser.parse_args()
    secret = getpass("密码（至少 12 位）: ")
    if secret != getpass("确认密码: "):
        parser.error("两次密码不一致")
    try:
        provision(get_settings().workbench_db, args.name, secret, args.role, args.stores)
    except sqlite3.IntegrityError:
        parser.error("账号已存在")
    print("已创建账号", args.name)
