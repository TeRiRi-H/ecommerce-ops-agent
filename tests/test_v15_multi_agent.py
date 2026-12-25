"""v1.5 tests covering V43–V45: 8-role registry, Blackboard replan, budget race, and CRM draft auth."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.modules.crm.ledger import CrmLedger
from app.modules.crm.profiles import CrmProfileService
from app.modules.multi_agent.drafts import generate_customer_draft
from app.modules.multi_agent.planner import ExecutionPlan, PlanNode, SharedBudget
from app.modules.multi_agent.registry import A2AMessage, list_registry, resolve_role, route_query, validate_message


def test_v43_registry_aliases_simple_query_and_a2a_validation():
    roles = list_registry(model_overrides={"inventory": "deepseek-inv"})
    assert len(roles) == 8
    assert resolve_role("analytics") == "sales_analyst"
    assert resolve_role("product") == "inventory"
    assert route_query(["sales"]) == []
    assert set(route_query(["sales", "inventory", "crm"])) == {"sales_analyst", "inventory", "customer_insight"}

    good = A2AMessage("t1", "r0", "supervisor", "inventory", "inventory", "2.0", 5, ("e1",), {})
    assert validate_message(good)["accepted"] is True

    with pytest.raises(PermissionError):
        validate_message(A2AMessage("t1", "r0", "supervisor", "content", "approve", "2.0", 5, (), {}))
    with pytest.raises(ValueError, match="版本过期"):
        validate_message(A2AMessage("t1", "r0", "supervisor", "inventory", "inventory", "1.0", 5, (), {}))


def test_v44_blackboard_partial_replan_stale_write_and_budget_race():
    plan = ExecutionPlan(
        "t-mkt",
        [
            PlanNode("inventory", "inventory", inputs={"sku": "P102"}),
            PlanNode("customers", "customer_insight", inputs={"seg": "s1"}),
            PlanNode("pricing", "procurement", depends_on=("inventory",), inputs={"cost": None}),
            PlanNode("marketing", "marketing", depends_on=("inventory", "customers", "pricing"), inputs={}),
            PlanNode("review", "review", depends_on=("marketing",), inputs={}),
        ],
        budget=SharedBudget(max_calls=10, max_replans=2),
    )
    execs = {
        "inventory": lambda _n, _b: {"status": "completed", "stock": 100},
        "customers": lambda _n, _b: {"status": "completed", "count": 100},
        "pricing": lambda n, _b: {"status": "completed", "cost": n.inputs["cost"]} if n.inputs["cost"] else {"status": "paused"},
        "marketing": lambda _n, _b: {"status": "completed", "draft": "20元券"},
        "review": lambda _n, _b: {"status": "rejected", "reason": "待补授权确认"},
    }
    first = plan.run(execs)
    assert first["statuses"]["pricing"] == "paused"
    assert first["statuses"]["marketing"] == "paused"
    assert first["call_counts"]["inventory"] == 1 and first["call_counts"]["customers"] == 1

    # Replan after supplying cost: inventory & customers MUST be reused (call_count stays 1).
    assert plan.replan_with_updated_inputs("pricing", {"cost": 7500}, ["marketing", "review"])
    second = plan.run(execs)
    assert second["statuses"]["inventory"] == "reused"
    assert second["statuses"]["customers"] == "reused"
    assert second["call_counts"]["inventory"] == 1 and second["call_counts"]["customers"] == 1
    assert second["statuses"]["review"] == "rejected"
    assert second["draft_only"] is True and second["coupon_receipts"] == 0

    # Stale branch write rejected.
    with pytest.raises(ValueError, match="过期分支"):
        plan.board.write("inventory", "dig", plan_version=1, evidence={"stale": True})

    # Concurrent race for final budget slot allows at most 1 winner.
    tight = SharedBudget(max_calls=1)
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(lambda _: int(tight.reserve(1)), range(2))) == 1


def test_v45_selected_customer_draft_cross_store_blocked_and_no_mutation():
    ledger = CrmLedger()
    profiles = CrmProfileService(ledger)
    c1 = ledger.ensure_customer("store_001", "微信小程序", "a1", name="甲")
    c2 = ledger.ensure_customer("store_001", "微信小程序", "a2", name="乙")
    c3 = ledger.ensure_customer("store_001", "微信小程序", "a3", name="丙")
    selected = [c1["customer_id"], c2["customer_id"], c3["customer_id"]]

    draft = generate_customer_draft(ledger, profiles, "store_001", selected, goal="积压外套")
    assert draft["draft_only"] is True and draft["persisted"] is False and draft["coupon_receipts"] == 0
    assert draft["selected_count"] == 3
    assert all(len(ledger.customers[("store_001", cid)]["tags"]) == 0 for cid in selected)

    # Replaying store_001 selected IDs on store_002 MUST be rejected.
    with pytest.raises(PermissionError, match="越权拒绝"):
        generate_customer_draft(ledger, profiles, "store_002", selected)
