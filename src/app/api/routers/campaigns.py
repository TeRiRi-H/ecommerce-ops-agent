"""Proactive inbox, A/B campaign ledger, and simulated delivery endpoints."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.routers.crm import get_crm_services
from app.modules.campaigns.inbox import ProactiveInbox
from app.modules.campaigns.ledger import CampaignLedger
from app.modules.campaigns.scenarios import run_scenario_a_overstock, run_scenario_b_recall
from app.services.accounts import Identity

router = APIRouter(tags=["campaigns"])
_INBOX = ProactiveInbox()
_LEDGER = CampaignLedger()


@router.get("/campaigns/{store}")
def overview(store: str, user: Identity):
    user.check(store)
    return {
        "store_id": store,
        "inbox": [v for v in _INBOX.items.values() if v["store_id"] == store],
        "campaigns": [v for v in _LEDGER.campaigns.values() if v["store_id"] == store],
        "external_sent_count": 0,
    }


class ScenarioABody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    coupon_cents: int = Field(default=2000, ge=1, le=12000)
    customer_count: int = Field(default=100, ge=1, le=500)


@router.post("/campaigns/{store}/scenario-a")
def trigger_a(store: str, body: ScenarioABody, user: Identity):
    user.check(store)
    if user.mode == "preview":
        raise HTTPException(403, "公开预览仅支持回放场景 A")
    return run_scenario_a_overstock(_LEDGER, store_id=store, coupon_cents=body.coupon_cents, customer_count=body.customer_count)


@router.post("/campaigns/{store}/scenario-b")
def trigger_b(store: str, user: Identity):
    user.check(store)
    if user.mode == "preview":
        raise HTTPException(403, "公开预览仅支持回放场景 B")
    crm_ledger, profiles = get_crm_services()
    return run_scenario_b_recall(crm_ledger, profiles, _INBOX, store_id=store)


@router.post("/campaigns/{store}/{campaign_id}/approve")
def approve(store: str, campaign_id: str, user: Identity):
    user.check(store)
    if user.mode == "preview":
        raise HTTPException(403, "公开预览禁止审批活动")
    try:
        return _LEDGER.approve(store, campaign_id, approver=user.name, role=user.role)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from None
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/campaigns/{store}/{campaign_id}/send-simulated")
def send_sim(store: str, campaign_id: str, user: Identity):
    user.check(store)
    if user.mode == "preview":
        raise HTTPException(403, "公开预览禁止模拟发放")
    try:
        return _LEDGER.send_simulated(store, campaign_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from None
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from None
