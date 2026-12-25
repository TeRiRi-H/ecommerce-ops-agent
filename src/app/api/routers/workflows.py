"""Declarative workflow validation, publish, rollback, runs, and approval endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.modules.workflows.compiler import WorkflowCompileError, compile_workflow
from app.modules.workflows.engine import WorkflowStore
from app.modules.workflows.templates import DAILY_REPORT_TEMPLATE
from app.services.accounts import Identity

router = APIRouter(prefix="/workflows/{store}", tags=["workflows"])
_STORE = WorkflowStore()


def _seed(store: str) -> None:
    if (store, "daily_report_v1") not in _STORE.definitions:
        _STORE.publish(store, "daily_report_v1", DAILY_REPORT_TEMPLATE)


class DefinitionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    definition: str | dict[str, Any]
    fmt: str = "auto"


class RunBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow_id: str = "daily_report_v1"
    window_key: str = "2026-12-25"
    dry_run: bool = True
    context: dict[str, Any] = Field(default_factory=dict)


class DecideBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: bool
    reason: str = Field(default="", max_length=200)


@router.get("")
def listing(store: str, user: Identity):
    user.check(store)
    _seed(store)
    items = []
    for (sid, wid), history in _STORE.definitions.items():
        if sid != store:
            continue
        active = next(h for h in reversed(history) if h["active"])
        items.append({
            "workflow_id": wid,
            "active_version": active["version"],
            "digest": active["compiled"]["digest"],
            "versions": len(history),
            "compiled": active["compiled"],
        })
    runs = [r for r in _STORE.runs.values() if r["store_id"] == store]
    reports = [r for r in _STORE.reports if r["store_id"] == store]
    return {"store_id": store, "workflows": items, "runs": [{k: v for k, v in r.items() if k != "compiled"} for r in runs], "reports": reports}


@router.post("/validate")
def validate(store: str, body: DefinitionBody, user: Identity):
    user.check(store)
    try:
        return {"valid": True, "compiled": compile_workflow(body.definition, fmt=body.fmt)}
    except WorkflowCompileError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/{workflow_id}/publish", status_code=201)
def publish(store: str, workflow_id: str, body: DefinitionBody, user: Identity):
    user.check(store)
    if user.mode == "preview":
        raise HTTPException(403, "公开预览禁止发布工作流")
    try:
        entry = _STORE.publish(store, workflow_id, body.definition)
        return {"workflow_id": workflow_id, "version": entry["version"], "digest": entry["compiled"]["digest"]}
    except WorkflowCompileError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/{workflow_id}/rollback")
def rollback(store: str, workflow_id: str, user: Identity):
    user.check(store)
    if user.mode == "preview":
        raise HTTPException(403, "公开预览禁止回滚工作流")
    try:
        prev = _STORE.rollback(store, workflow_id)
        return {"workflow_id": workflow_id, "version": prev["version"], "digest": prev["compiled"]["digest"]}
    except (KeyError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/runs", status_code=201)
def start(store: str, body: RunBody, user: Identity):
    user.check(store)
    _seed(store)
    if not body.dry_run and user.mode == "preview":
        raise HTTPException(403, "公开预览仅允许沙箱试跑（dry_run=true）")
    try:
        return _STORE.start_run(store, body.workflow_id, window_key=body.window_key,
                                context={"store_id": store, **body.context}, dry_run=body.dry_run)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from None


@router.post("/runs/{run_id}/decide")
def decide(store: str, run_id: str, body: DecideBody, user: Identity):
    user.check(store)
    if user.mode == "preview":
        raise HTTPException(403, "公开预览禁止审批工作流")
    try:
        return _STORE.decide_approval(run_id, approved=body.approved, approver=user.name)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


class NlDraftBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instruction: str = Field(min_length=1, max_length=400)
    allow_todo: bool = True


@router.post("/nl-draft")
def nl_draft(store: str, body: NlDraftBody, user: Identity):
    user.check(store)
    from app.modules.workflows.nl_generator import generate_nl_workflow_draft

    try:
        return generate_nl_workflow_draft(body.instruction, store_id=store, allow_todo=body.allow_todo)
    except (WorkflowCompileError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from None
