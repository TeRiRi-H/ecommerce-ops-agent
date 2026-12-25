"""Scenario C: VIP refund care deduplicated by refund_id with independent compensation approval."""
from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.modules.crm.ledger import CrmLedger
from app.modules.crm.profiles import CrmProfileService


class RefundCareService:
    """Replaying the same refund produces at most 1 care item, 1 reversal, and 1 compensation proposal."""

    def __init__(self, crm_ledger: CrmLedger, profiles: CrmProfileService) -> None:
        self.crm_ledger = crm_ledger
        self.profiles = profiles
        self.care_items: dict[tuple[str, str], dict[str, Any]] = {}
        self.compensations: dict[tuple[str, str], dict[str, Any]] = {}

    def handle_refund(
        self,
        store_id: str,
        *,
        order_id: str,
        refund_id: str,
        refund_cents: int,
        policy_available: bool = True,
        owner: str = "service_lead",
    ) -> dict[str, Any]:
        key = (store_id, refund_id)
        if key in self.care_items:
            return {"duplicate": True, "care": self.care_items[key], "compensation": self.compensations.get(key)}

        reversal = self.crm_ledger.apply_order_refunded(
            store_id, order_id=order_id, refund_id=refund_id, refund_cents=refund_cents
        )
        # Missing policy creates only a manual todo, never proposes auto-compensation.
        advice = (
            "核对售后政策并联系 VIP 确认体验，可选申请 10 元关怀券（须主管独立批准）。"
            if policy_available
            else "缺少有效售后制度，仅创建人工跟进待办，禁止自动提议补偿。"
        )
        care = {
            "care_id": "care-" + uuid4().hex[:10],
            "store_id": store_id,
            "order_id": order_id,
            "refund_id": refund_id,
            "owner": owner,
            "policy_available": policy_available,
            "reversal_status": reversal["status"],
            "advice": advice,
            "status": "todo_manual" if not policy_available else "pending_care",
        }
        self.care_items[key] = care

        comp = None
        if policy_available:
            comp = {
                "comp_id": "comp-" + uuid4().hex[:10],
                "store_id": store_id,
                "refund_id": refund_id,
                "amount_cents": 1000,
                "state": "pending_approval",
                "coupon_issued": False,
                "external_sent": False,
            }
            self.compensations[key] = comp
        return {"duplicate": False, "care": care, "compensation": comp}

    def decide_compensation(self, store_id: str, refund_id: str, *, approved: bool, approver: str, role: str) -> dict[str, Any]:
        if role not in ("reviewer", "admin"):
            raise PermissionError("补偿审批须由业务主管执行")
        key = (store_id, refund_id)
        comp = self.compensations.get(key)
        if not comp:
            raise KeyError("补偿申请不存在")
        comp["state"] = "approved" if approved else "rejected"
        comp["approver"] = approver
        comp["coupon_issued"] = bool(approved)
        comp["simulated"] = True
        return dict(comp)
