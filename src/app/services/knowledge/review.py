from datetime import date
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from app.services import full, supply


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["propose", "edit", "confirm", "reject", "expire"]
    id: str = ""
    revision: int = Field(default=0, ge=0)
    version: str = ""
    part: int = Field(default=1, ge=1)
    note: str = Field(default="", max_length=600)
    sku: str = Field(default="", max_length=40)
    pack: int | None = Field(default=None, ge=1, le=100000)
    days: int = Field(default=30, ge=1, le=365)
    replaces: str = ""


def log(db, key, actor, op):
    db.execute(
        """INSERT INTO memory_log SELECT space,store_id,id,revision,%s,%s,to_jsonb(m),now()
        FROM business_memory m WHERE space=%s AND store_id=%s AND id=%s""",
        (actor, op, *key),
    )


def transition(db, key, actor, state):
    db.execute(
        """UPDATE business_memory SET state=%s,reviewer=%s,revision=revision+1
        WHERE space=%s AND store_id=%s AND id=%s""",
        (state, actor, *key),
    )
    log(db, key, actor, state)


def expire(db, scope):
    rows = db.execute(
        """SELECT m.id FROM business_memory m JOIN knowledge_documents d USING(space,store_id,version)
        WHERE space=%s AND store_id=%s AND m.state IN ('pending','confirmed')
        AND (m.expires<=now() OR d.expires<=now() OR d.state<>'active') ORDER BY m.id FOR UPDATE OF m""",
        scope,
    )
    for r in rows:
        transition(db, (*scope, r["id"]), "system", "expired")


def change(db, user, store: str, b: Change) -> dict:
    write = b.action in ("propose", "edit")
    full.authorize(user, store, "create" if write else "review_memory")
    scope = full.space(), store
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,1))", (str(scope),))
    expire(db, scope)
    key = (*scope, uuid4().hex if b.action == "propose" else b.id)
    if b.action == "propose":
        source = db.execute(
            """SELECT expires FROM knowledge_parts JOIN knowledge_documents USING(space,store_id,version)
            WHERE space=%s AND store_id=%s AND version=%s AND part=%s AND state='active' AND expires>now()""",
            (*scope, b.version, b.part),
        ).fetchone()
        if not source:
            raise HTTPException(409, "引用已失效")
        if (
            b.replaces
            and not db.execute(
                """SELECT 1 FROM business_memory WHERE space=%s AND store_id=%s
            AND id=%s AND state='confirmed'""",
                (*scope, b.replaces),
            ).fetchone()
        ):
            raise HTTPException(409, "被替换的记忆已变化")
        if not b.note or bool(b.sku) != (b.pack is not None):
            raise HTTPException(422, "请填写内容，SKU 与箱规需同时提供")
        if b.sku and b.sku not in supply.current(db, store, date.today().isoformat())["items"]:
            raise HTTPException(422, "找不到本店 SKU")
        db.execute(
            """INSERT INTO business_memory(space,store_id,id,version,part,text_value,sku,pack,author,replaces,expires)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,least(%s,now()+%s*interval '1 day'))""",
            (
                *key,
                b.version,
                b.part,
                b.note,
                b.sku or None,
                b.pack,
                user.name,
                b.replaces or None,
                source["expires"],
                b.days,
            ),
        )
        log(db, key, user.name, "propose")
    else:
        update(db, key, user, b)
    return {"id": key[-1]}


def update(db, key, user, b):
    row = db.execute(
        "SELECT * FROM business_memory WHERE space=%s AND store_id=%s AND id=%s FOR UPDATE", key
    ).fetchone()
    expected = "confirmed" if b.action == "expire" else "pending"
    if not row or row["state"] != expected or row["revision"] != b.revision:
        raise HTTPException(409, "记忆已变化，请刷新后复核")
    if b.action == "edit":
        if user.name != row["author"] or not b.note:
            raise HTTPException(403, "仅提议人可修改非空候选")
        db.execute(
            """UPDATE business_memory SET text_value=%s,revision=revision+1
            WHERE space=%s AND store_id=%s AND id=%s""",
            (b.note, *key),
        )
        log(db, key, user.name, "edit")
        return
    if b.action == "confirm":
        if row["author"] == user.name:
            raise HTTPException(403, "请由另一位主管确认")
        if row["replaces"]:
            old = (*key[:2], row["replaces"])
            if not db.execute(
                """SELECT 1 FROM business_memory WHERE space=%s AND store_id=%s AND id=%s
                AND state='confirmed' FOR UPDATE""",
                old,
            ).fetchone():
                raise HTTPException(409, "原记忆已失效")
            transition(db, old, user.name, "replaced")
        if (
            row["sku"]
            and db.execute(
                """SELECT 1 FROM business_memory WHERE space=%s AND store_id=%s
                AND sku=%s AND state='confirmed'""",
                (*key[:2], row["sku"]),
            ).fetchone()
        ):
            raise HTTPException(409, "请显式指定替换已有箱规")
    transition(
        db, key, user.name, {"expire": "expired", "confirm": "confirmed", "reject": "rejected"}[b.action]
    )


def listing(db, store: str) -> list:
    rows = db.execute(
        """SELECT m.*,d.filename,d.state='active' AND d.expires>now() AND m.expires>now() valid
        FROM business_memory m JOIN knowledge_documents d USING(space,store_id,version)
        WHERE space=%s AND store_id=%s ORDER BY valid DESC,m.expires DESC,m.id""",
        (full.space(), store),
    ).fetchall()
    if rows:
        items = supply.current(db, store, date.today().isoformat())["items"]
        for row in rows:
            if not row["valid"] and row["state"] in ("confirmed", "pending"):
                row["state"] = "expired"
            row["current_pack"] = items.get(row["sku"], {}).get("pack")
            row["conflict"] = bool(row["sku"] and row["current_pack"] != row["pack"])
    return rows


def verify_submission(db, store: str, quantities: dict, quote: dict) -> None:
    """Block delegated submission on a confirmed conflict. Never rewrite a quote."""
    from app.config import get_settings

    if not get_settings().knowledge_enabled:
        return
    scope = full.space(), store
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,1))", (str(scope),))
    rows = db.execute(
        """SELECT m.sku, m.pack FROM business_memory m
        JOIN knowledge_documents d USING(space,store_id,version)
        WHERE space=%s AND store_id=%s AND m.state='confirmed' AND m.expires>clock_timestamp()
          AND d.state='active' AND d.expires>clock_timestamp() AND m.sku=ANY(%s)""",
        (*scope, list(quantities)),
    )
    for row in rows:
        sku = row["sku"]
        if quantities[sku] and quote["items"][sku]["pack"] != row["pack"]:
            raise HTTPException(409, f"{sku} 已确认记忆与采购箱规冲突，请人工复核后送审")
