"""v2.1 tests covering V54–V55: VIP refund care dedupe, restricted dev tools, and isolated fault lab."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.modules.crm.ledger import CrmLedger
from app.modules.crm.profiles import CrmProfileService
from app.modules.lab.dev_tools import inspect_mcp_tool, logical_topology
from app.modules.lab.fault_lab import FaultLab
from app.modules.lab.refund_care import RefundCareService
from server import app


def test_v54_vip_refund_care_dedupe_policy_missing_and_reject():
    crm = CrmLedger()
    prof = CrmProfileService(crm)
    care = RefundCareService(crm, prof)
    crm.apply_order_paid("store_001", order_id="O-VIP", channel="微信小程序", external_id="vip1",
                         amount_cents=120000, occurred_at="2026-12-20")

    r1 = care.handle_refund("store_001", order_id="O-VIP", refund_id="REF-1", refund_cents=20000, policy_available=True)
    r2 = care.handle_refund("store_001", order_id="O-VIP", refund_id="REF-1", refund_cents=20000, policy_available=True)
    assert not r1["duplicate"] and r2["duplicate"] is True
    assert len(care.care_items) == 1 and len(care.compensations) == 1

    # Missing policy only creates manual todo, no compensation proposal.
    r_np = care.handle_refund("store_001", order_id="O-VIP", refund_id="REF-2", refund_cents=10000, policy_available=False)
    assert r_np["care"]["status"] == "todo_manual" and r_np["compensation"] is None

    # Rejected compensation issues zero coupons.
    decided = care.decide_compensation("store_001", "REF-1", approved=False, approver="rev", role="reviewer")
    assert decided["state"] == "rejected" and decided["coupon_issued"] is False


def test_v55_dev_tools_fault_lab_isolation_and_preview_blocked(monkeypatch):
    assert inspect_mcp_tool("erp.get_in_transit")["allowed"] is True
    with pytest.raises(PermissionError, match="任意外部地址"):
        inspect_mcp_tool("erp.get_in_transit", target_url="http://169.254.169.254")
    with pytest.raises(PermissionError, match="未登记工具"):
        inspect_mcp_tool("exec.bash")
    assert all("password" not in str(s).lower() and "127.0.0.1" not in str(s) for s in logical_topology())

    lab = FaultLab()
    e_a = lab.inject_event("space-a", trace_id="t1", event_type="order.refunded", fail=True)
    lab.inject_event("space-b", trace_id="t2", event_type="order.refunded", fail=True)
    lab.replay_dlq("space-a", e_a["event_id"])
    assert lab.snapshot("space-a")["backlog"] == 0 and lab.snapshot("space-a")["retries"] == 1
    lab.reset("space-a")
    assert lab.snapshot("space-a")["events"] == []
    assert lab.snapshot("space-b")["backlog"] == 1  # sibling space intact!

    monkeypatch.setattr(get_settings(), "environment", "production")
    with TestClient(app, client=("preview-lab", 50000)) as client:
        assert client.post("/api/lab/runs", json={"lab_space": "space-a"}).status_code == 403
