"""Multi-agent registry, structured plan execution, and CRM-selected draft API."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.routers.crm import get_crm_services
from app.modules.multi_agent.drafts import generate_customer_draft
from app.modules.multi_agent.planner import ExecutionPlan, PlanNode, SharedBudget
from app.modules.multi_agent.registry import list_registry
from app.services.accounts import Identity

router = APIRouter(prefix="/multi-agent", tags=["multi-agent"])


@router.get("/registry")
def registry(user: Identity):
    del user
    return {"roles": list_registry(), "external_a2a_enabled": False}


class DraftBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_ids: list[str] = Field(min_length=1, max_length=200)
    goal: str = Field(default="库存积压定向营销草案", max_length=120)
    as_of: str = "2026-12-25"
    nl_condition: str | None = Field(default=None, max_length=200)


@router.post("/{store}/drafts")
def create_draft(store: str, body: DraftBody, user: Identity):
    user.check(store)
    ledger, profiles = get_crm_services()
    try:
        return generate_customer_draft(
            ledger, profiles, store, body.customer_ids,
            goal=body.goal, as_of=body.as_of, nl_condition=body.nl_condition,
        )
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


class PlanRunBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str = "draft-plan-1"
    cost_available: bool = True
    sku: str = "P102"


@router.post("/{store}/plan-run")
def run_plan(store: str, body: PlanRunBody, user: Identity):
    user.check(store)
    plan = ExecutionPlan(
        body.task_id,
        [
            PlanNode("inventory", "inventory", inputs={"store": store, "sku": body.sku}),
            PlanNode("customers", "customer_insight", inputs={"store": store}),
            PlanNode("pricing", "procurement", depends_on=("inventory",), inputs={"cost_available": body.cost_available}),
            PlanNode("marketing", "marketing", depends_on=("inventory", "customers", "pricing"), inputs={"sku": body.sku}),
            PlanNode("review", "review", depends_on=("marketing",), inputs={}),
        ],
        budget=SharedBudget(max_calls=10, max_replans=2),
    )
    executors: dict[str, Any] = {
        "inventory": lambda n, _b: {"status": "completed", "sku": body.sku, "stock": 100},
        "customers": lambda n, _b: {"status": "completed", "matched": 100},
        "pricing": lambda n, _b: (
            {"status": "completed", "cost_cents": 7500}
            if n.inputs["cost_available"]
            else {"status": "paused", "gap": "缺少成本价，暂停报价分支"}
        ),
        "marketing": lambda n, _b: {"status": "completed", "draft": "20 元券方案草案"},
        "review": lambda n, _b: {"status": "completed", "advice": "建议核对毛利率后提交人工审批"},
    }
    return plan.run(executors)
