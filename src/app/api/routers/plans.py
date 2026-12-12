"""One open replenishment plan per store. Each transition appends a full revision."""
import json
import secrets
from contextlib import closing
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.config import get_settings
from app.services.accounts import Identity, connect, login, logout
from app.services.diagnosis import INVENTORY_SQL
from app.services.sql_guard import execute_guarded_duckdb_query

router = APIRouter(tags=["workbench"])
OPEN = {"draft", "pending", "returned"}


class Credentials(BaseModel):
    name: str = Field(max_length=32)
    password: SecretStr


@router.post("/session")
def start(body: Credentials):
    return login(body.name, body.password.get_secret_value())


@router.delete("/session")
def end(request: Request):
    return logout(request)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    plan: str = Field(default="", max_length=32)
    version: int = Field(ge=0, strict=True)
    action: Literal["save", "submit", "return", "approve", "cancel"]
    note: str = Field(default="", max_length=300)
    snapshot: list[dict] = Field(default_factory=list, max_length=200)
    quantities: dict[str, Annotated[int, Field(ge=0, le=999999, strict=True)]] = Field(
        default_factory=dict, max_length=200
    )


def history(db, scope, plan):
    rows = db.execute("""SELECT plan,version,status,actor,note,snapshot,quantities,created
        FROM plan_events WHERE space=? AND store=? AND plan=? ORDER BY version DESC""",
                      (*scope, plan)).fetchall()
    return [dict(dict(r), snapshot=json.loads(r["snapshot"]), quantities=json.loads(r["quantities"]))
            for r in rows]


@router.get("/plans/{store}")
def plans(store: str, user: Identity, plan: str = ""):
    user.check(store)
    if user.mode == "preview":
        return {"recent": [], "events": []}
    scope = user.mode, store
    with closing(connect(get_settings().workbench_db)) as db, db:
        db.execute("BEGIN")
        rows = db.execute("""SELECT plan,status,created FROM plan_events WHERE seq IN (
            SELECT MAX(seq) FROM plan_events WHERE space=? AND store=? GROUP BY plan
        ) ORDER BY seq DESC""", scope).fetchall()
        if not plan and rows and rows[0]["status"] in OPEN:
            plan = rows[0]["plan"]
        events = history(db, scope, plan) if plan else []
        if plan and not events:
            raise HTTPException(404, "找不到该补货单")
        return {"recent": [dict(r) for r in rows], "events": events}


@router.post("/plans/{store}")
async def change(store: str, body: Change, request: Request, user: Identity):
    user.check(store)
    review = body.action in ("approve", "return")
    if user.role != ("reviewer" if review else "operator"):
        raise HTTPException(403, "当前角色不能执行此操作")
    if body.action == "return" and not body.note:
        raise HTTPException(422, "请填写退回原因")
    if (review or body.action == "cancel") and (body.quantities or body.snapshot):
        raise HTTPException(422, "此操作不允许修改商品明细")
    scope = user.mode, store
    # DuckDB is a read-only seed for this workflow. Recompute the source independently.
    rows = []
    if body.action in ("save", "submit", "approve"):
        result = execute_guarded_duckdb_query(request.state.duck_db_conn, INVENTORY_SQL, store)
        if not result["ok"]:
            raise HTTPException(503, "库存复核失败，请稍后重试")
        rows = result["rows"]
    with closing(connect(get_settings().workbench_db)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        latest = db.execute("""SELECT * FROM plan_events WHERE space=? AND store=?
                               ORDER BY seq DESC LIMIT 1""", scope).fetchone()
        active = latest if latest and latest["status"] in OPEN else None
        if ((body.plan, body.version) != ((active["plan"], active["version"]) if active else ("", 0))):
            raise HTTPException(409, "补货单已发生变化，请刷新单据后重试")
        if review:
            if not active or active["status"] != "pending":
                raise HTTPException(409, "只有待审批单据可以复核")
            if active["actor"] == user.name:
                raise HTTPException(403, "不能审批自己提交的单据")
        elif active:
            if active["status"] == "pending":
                raise HTTPException(409, "审批期间不能修改单据")
            owner = db.execute("SELECT actor FROM plan_events WHERE plan=? AND version=1",
                               (active["plan"],)).fetchone()[0]
            if owner != user.name:
                raise HTTPException(403, "只有创建人能修改补货单")
        elif body.action == "cancel":
            raise HTTPException(409, "没有可作废的草稿")

        if review or body.action == "cancel":
            snapshot, quantities = active["snapshot"], active["quantities"]
            if body.action == "approve" and rows != json.loads(snapshot):
                raise HTTPException(409, "库存或数据日期已变化，请退回运营重新核对")
        else:
            if rows != body.snapshot:
                raise HTTPException(409, "库存或数据日期已变化，请重新取数并确认")
            if set(body.quantities) != {r["商品ID"] for r in rows} or not any(body.quantities.values()):
                raise HTTPException(422, "请核对商品范围，至少有一款补货数量大于零")
            snapshot = json.dumps(rows, sort_keys=True, ensure_ascii=False)
            quantities = json.dumps(body.quantities, sort_keys=True)
            if db.execute("""SELECT 1 FROM plan_events WHERE space=? AND store=? AND status='approved'
                    AND snapshot=? AND quantities=?""", (*scope, snapshot, quantities)).fetchone():
                raise HTTPException(409, "相同库存快照和数量的补货单已通过，请勿重复提交")

        status = {"save": "draft", "submit": "pending", "return": "returned",
                  "approve": "approved", "cancel": "cancelled"}[body.action]
        plan = body.plan or secrets.token_hex(6).upper()
        db.execute("""INSERT INTO plan_events
            (space,store,plan,version,status,actor,note,snapshot,quantities,created)
            VALUES (?,?,?,?,?,?,?,?,?,?)""", (*scope, plan, body.version + 1, status, user.name,
                    body.note, snapshot, quantities, datetime.now(timezone.utc).isoformat()))
        return {"plan": plan, "version": body.version + 1, "status": status}
