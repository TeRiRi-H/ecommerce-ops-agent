"""Scenario C refund care, restricted developer tools, and isolated fault lab endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.routers.crm import get_crm_services
from app.modules.lab.dev_tools import inspect_mcp_tool, logical_topology
from app.modules.lab.fault_lab import FaultLab
from app.modules.lab.refund_care import RefundCareService
from app.services.accounts import Identity

router = APIRouter(tags=["lab"])
_LAB = FaultLab()
_CARE: RefundCareService | None = None


def _care() -> RefundCareService:
    global _CARE
    if _CARE is None:
        ledger, profiles = get_crm_services()
        _CARE = RefundCareService(ledger, profiles)
    return _CARE


@router.get("/developer/topology")
def topology(user: Identity):
    del user
    return {"services": logical_topology(), "credentials_exposed": False}


@router.get("/developer/mcp-inspect")
def mcp_inspect(user: Identity, tool: str = Query(...), target_url: str | None = Query(default=None)):
    del user
    try:
        return inspect_mcp_tool(tool, target_url=target_url)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None


@router.get("/lab/runs")
def lab_snapshot(user: Identity, lab_space: str = Query(default="default")):
    del user
    return _LAB.snapshot(lab_space)


class LabInjectBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lab_space: str = Field(default="default", min_length=1, max_length=40)
    trace_id: str = Field(default="trace-lab-001", min_length=1, max_length=64)
    event_type: str = Field(default="order.refunded", min_length=1, max_length=64)
    fail: bool = False


@router.post("/lab/runs")
def lab_inject(body: LabInjectBody, user: Identity):
    if user.mode == "preview":
        raise HTTPException(403, "公开访客禁止向实验室注入故障")
    return _LAB.inject_event(body.lab_space, trace_id=body.trace_id, event_type=body.event_type, fail=body.fail)


@router.post("/lab/reset")
def lab_reset(user: Identity, lab_space: str = Query(default="default")):
    if user.mode == "preview":
        raise HTTPException(403, "公开访客禁止重置实验室")
    return _LAB.reset(lab_space)


class RefundCareBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    order_id: str
    refund_id: str
    refund_cents: int = Field(ge=1)
    policy_available: bool = True


@router.post("/lab/{store}/refund-care")
def refund_care(store: str, body: RefundCareBody, user: Identity):
    user.check(store)
    if user.mode == "preview":
        raise HTTPException(403, "公开访客禁止触发退款关怀写入")
    return _care().handle_refund(
        store, order_id=body.order_id, refund_id=body.refund_id,
        refund_cents=body.refund_cents, policy_available=body.policy_available,
    )
