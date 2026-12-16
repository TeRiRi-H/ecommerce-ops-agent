import json
from datetime import date

from fastapi import APIRouter, Request, Query, Form, HTTPException, UploadFile, Response
from pydantic import BaseModel, ConfigDict

from app.services import full, supply
from app.services.accounts import Identity
from app.api.routers.tasks import Token
from app.services.task_store import command

router = APIRouter(prefix="/supply", tags=["supply"])


@router.get("/{store}/template")
def template(store: str, user: Identity):
    full.authorize(user, store, "create")
    return Response("\ufeff"+supply.template(store), media_type="text/csv")


@router.post("/{store}/preview")
def preview(store: str, user: Identity, file: UploadFile, mapping: str = Form("{}")):
    full.authorize(user, store, "create")
    buf = file.file.read(2_000_001)
    if len(buf)>2_000_000:
        raise HTTPException(413,"文件不能超过 2 MB")
    try:
        data, errors = supply.parse(buf,file.filename or "",store,json.loads(mapping),date.today().isoformat())
    except Exception as exc:
        raise HTTPException(422, str(exc)[:160] if isinstance(exc,ValueError) else "无法读取文件或列映射") from None
    if errors:
        return {"errors":errors}
    with full.database() as db:
        return supply.preview(db,user,data)


class Activation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str
    previous: str


@router.post("/{store}/activate")
def activate(store: str, user: Identity, token: Token, body: Activation):
    full.authorize(user, store, "create")
    with full.database() as db:
        return command(db,user,store,"activate",token,body.model_dump(),
                       lambda: supply.activate(db,store,user,body.version,body.previous))


@router.get("/{store}/quote")
def quote_for_store(store: str, request: Request, user: Identity, days: int = Query(7, ge=1, le=90)):
    from app.services.planning.quote import quote, stock_rows
    from app.services.tools.erp import sandbox
    user.check(store)
    today = date.today().isoformat()
    if user.mode=="full":
        with full.database() as db:
            source = supply.current(db,store,today)
    else:
        source = sandbox(store,today)
    rows = stock_rows(request.state.duck_db_conn,store)
    return quote(rows,source,days)
