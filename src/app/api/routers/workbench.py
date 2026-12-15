from __future__ import annotations

import json
import re
from typing import Annotated, Any, AsyncIterator, Literal
from contextlib import aclosing

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.services.accounts import Identity, current_user
from app.services.harness.gateway import Gateway
from app.services.agent_runner import run_agent_stream
from app.services.dialogue import Context
from app.services.tool_agent import run_tools
from app.services.ecommerce_seed import (
    STORES,
    fetch_schema_with_counts,
    get_schema_xml,
    get_store_by_id,
)
from app.services.eval_suite import EVAL_CASES, run_eval_suite
from app.services.skills_registry import SKILLS_REGISTRY
from app.services.sql_guard import execute_guarded_duckdb_query

router = APIRouter(tags=["workbench"])


def _get_duckdb(request: Request) -> duckdb.DuckDBPyConnection:
    return request.state.duck_db_conn


class WorkbenchChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    store_id: str = Field(default="store_001")
    mode: str = Field(default="generate")
    engine: Literal["auto", "pi"] = "auto"
    context: Context | None = None
    force_demo: bool = Field(default=False)
    api_key: str | None = Field(default=None)
    base_url: str | None = Field(default=None)
    model: str | None = Field(default=None)


class SqlVerifyRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=4000)
    store_id: str = Field(default="store_001")


def _sse_line(event_type: str, data: dict[str, Any]) -> str:
    return f"event: {event_type}\ndata: {json.dumps(jsonable_encoder(data), ensure_ascii=False)}\n\n"


@router.get("/health")
async def workbench_health(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
) -> dict[str, Any]:
    settings = get_settings()
    tables_count = len(conn.execute("SHOW TABLES").fetchall())
    has_server_key = bool(settings.openai_api_key.strip()) and not settings.demo_mode_only
    return {
        "status": "ok",
        "service": "星帆 · 电商经营 Agent",
        "sandbox_tables": tables_count,
        "server_llm_configured": has_server_key,
        "default_model": settings.openai_model if has_server_key else "Built-in Sandbox Engine",
        "demo_mode_available": True,
        "pi_enabled": settings.pi_enabled and has_server_key,
    }


@router.get("/stores")
async def list_stores(user: Identity, request: Request) -> dict[str, Any]:
    dates = dict(_get_duckdb(request).execute(
        "SELECT store_id, MAX(metric_date) FROM daily_metrics GROUP BY store_id"
    ).fetchall())
    return {
        "stores": [{**s, "as_of": dates.get(s["store_id"])} for s in STORES if s["store_id"] in user.stores],
        "default_store_id": user.stores[0],
        "user": {"name": user.name, "mode": user.mode, "role": user.role},
    }


@router.get("/skills")
async def list_skills() -> dict[str, Any]:
    return {"skills": [s.to_dict() for s in SKILLS_REGISTRY]}


@router.get("/schema")
async def get_store_schema(
    user: Identity,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
    store_id: str = Query(default="store_001"),
) -> dict[str, Any]:
    store = get_store_by_id(store_id)
    if not store:
        raise HTTPException(status_code=404, detail=f"未找到店铺: {store_id}")
    user.check(store_id)
    tables = fetch_schema_with_counts(conn, store_id=store_id)
    return {
        "store": store,
        "tables": tables,
        "tables_schema_xml": get_schema_xml(store_id=store_id),
    }


@router.post("/sql/verify")
async def verify_sql(
    user: Identity,
    payload: SqlVerifyRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
) -> dict[str, Any]:
    if not get_store_by_id(payload.store_id):
        raise HTTPException(status_code=400, detail=f"无效店铺上下文: {payload.store_id}")
    user.check(payload.store_id)
    return execute_guarded_duckdb_query(
        base_conn=conn,
        sql=payload.sql,
        trusted_store_id=payload.store_id,
    )


@router.get("/eval/cases")
async def get_eval_cases(user: Identity) -> dict[str, Any]:
    return {"cases": [c.to_dict() for c in EVAL_CASES if c.trusted_store_id in user.stores]}


@router.post("/eval/run")
async def execute_eval(
    user: Identity,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
) -> dict[str, Any]:
    return run_eval_suite(conn, user.stores)


@router.post("/chat/stream")
async def stream_workbench_chat(
    user: Identity,
    payload: WorkbenchChatRequest,
    request: Request,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
) -> StreamingResponse:
    if not get_store_by_id(payload.store_id):
        raise HTTPException(status_code=400, detail=f"无效授权店铺: {payload.store_id}")

    user.check(payload.store_id)
    settings = get_settings()
    if payload.engine == "pi" and payload.mode != "agent":
        raise HTTPException(422, "Pi 仅支持经营 Agent")
    if payload.engine == "pi" and user.mode == "preview":
        raise HTTPException(403, "公开预览仅可使用本地规则")
    header_key = (request.headers.get("X-LLM-API-Key") or "").strip()
    header_base = (request.headers.get("X-LLM-Base-URL") or "").strip()
    header_model = (request.headers.get("X-LLM-Model") or "").strip()

    user_key = (payload.api_key or header_key).strip()
    effective_key = user_key or ("" if settings.demo_mode_only else settings.openai_api_key.strip())
    effective_base = settings.openai_base_url.strip()
    if user_key:
        effective_base = (payload.base_url or header_base or effective_base).strip()
    effective_model = settings.openai_model.strip()
    if user_key:
        effective_model = (payload.model or header_model or effective_model).strip()

    def authorized() -> bool:
        try:
            actor = current_user(request)
            actor.check(payload.store_id)
            return (actor.mode, actor.name, actor.role) == (user.mode, user.name, user.role)
        except HTTPException:
            return False

    async def event_generator() -> AsyncIterator[str]:
        try:
            cfg = {"api_key": effective_key, "base_url": effective_base, "model": effective_model,
                   "force_demo": "1" if payload.force_demo else ""}
            if user.mode == "preview":
                cfg = {"api_key": "", "force_demo": "1"}
            if payload.engine == "pi":
                cfg = {"engine": "pi", "base_url": settings.openai_base_url,
                       "model": settings.openai_model, "force_demo": payload.force_demo,
                       "api_key": settings.openai_api_key.strip()
                       if settings.pi_enabled and not settings.demo_mode_only else ""}
            if payload.mode == "agent":
                events = run_tools(conn, payload.question, payload.store_id, payload.context, cfg,
                                   Gateway(authorized))
            else:
                events = run_agent_stream(conn, payload.question, payload.store_id, payload.mode, cfg)
            async with aclosing(events):
                async for ev_type, ev_data in events:
                    yield _sse_line(ev_type, ev_data)
        except Exception as exc:
            # Sanitize potential secret fragments if any error echoes auth headers
            safe_err = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "sk-***", str(exc))
            yield _sse_line("error", {"error": safe_err})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
