"""v1.8 tests covering V48–V52: proactive inbox, exact margin, A/B closures, and concurrency."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.modules.campaigns.inbox import ProactiveInbox
from app.modules.campaigns.ledger import CampaignLedger, check_margin_cross_mult, compute_roi
from app.modules.campaigns.scenarios import run_scenario_a_overstock, run_scenario_b_recall
from app.modules.crm.ledger import CrmLedger
from app.modules.crm.profiles import CrmProfileService


def test_v48_inbox_window_dedupe_cooldown_and_reject_reason():
    inbox = ProactiveInbox(cooldown_minutes=60)
    r1 = inbox.trigger("store_001", source="schedule", kind="dormant_recall", window_key="2026-W52", invoke_model=True)
    r2 = inbox.trigger("store_001", source="schedule", kind="dormant_recall", window_key="2026-W52", invoke_model=True)
    assert not r1["duplicate"] and r2["duplicate"] is True
    assert inbox.model_calls == 1

    # Different window inside cooldown still skips model call.
    r3 = inbox.trigger("store_001", source="event", kind="dormant_recall", window_key="2026-W52-extra", invoke_model=True)
    assert r3["item"]["in_cooldown"] is True and inbox.model_calls == 1

    with pytest.raises(ValueError, match="原因"):
        inbox.decide("store_001", r1["item"]["item_id"], action="reject", actor="op", reason="")
    with pytest.raises(PermissionError):
        inbox.decide("store_001", r1["item"]["item_id"], action="accept", actor="guest", reason="ok", authorized=False)


def test_v49_v50_scenario_a_margin_concurrency_and_idempotent_coupons():
    assert check_margin_cross_mult(price_cents=12000, cost_cents=7500, coupon_cents=2000)["ok"] is True
    assert check_margin_cross_mult(price_cents=12000, cost_cents=7500, coupon_cents=2100)["ok"] is False
    assert compute_roi(5000, 0)["label"] == "不可计算"

    ledger = CampaignLedger()
    ok = run_scenario_a_overstock(ledger, coupon_cents=2000, customer_count=100)
    assert ok["violations"] == [] and ok["worst_cost_cents"] == 200_000

    bad_coupon = run_scenario_a_overstock(ledger, coupon_cents=2100, customer_count=100)
    assert bad_coupon["violations"] and "25%" in bad_coupon["violations"][0]

    bad_count = run_scenario_a_overstock(ledger, coupon_cents=2000, customer_count=101)
    assert bad_count["violations"] and "超过可售库存" in bad_count["violations"][0]

    # Race two approvals for the same remaining budget/stock: only one succeeds.
    race_ledger = CampaignLedger()
    race_ledger.seed("store_001", "P102", budget_cents=200_000, stock=100)
    c1 = race_ledger.create_draft("store_001", name="c1", sku="P102", customer_ids=[f"U{i}" for i in range(100)],
                                  price_cents=12000, cost_cents=7500, coupon_cents=2000, budget_cents=200_000)
    c2 = race_ledger.create_draft("store_001", name="c2", sku="P102", customer_ids=[f"V{i}" for i in range(100)],
                                  price_cents=12000, cost_cents=7500, coupon_cents=2000, budget_cents=200_000)
    def try_approve(cid):
        try:
            race_ledger.approve("store_001", cid, approver="rev", role="reviewer")
            return 1
        except RuntimeError:
            return 0
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(try_approve, [c1["campaign_id"], c2["campaign_id"]])) == 1

    # Approve and replay send twice: exact coupon count, unknown receipt frozen, opt-out excluded.
    winner = c1["campaign_id"] if race_ledger.campaigns[c1["campaign_id"]]["state"] == "approved" else c2["campaign_id"]
    first_cust = race_ledger.campaigns[winner]["customer_ids"][0]
    second_cust = race_ledger.campaigns[winner]["customer_ids"][1]
    s1 = race_ledger.send_simulated("store_001", winner, opted_out={first_cust}, unknown_receipt_ids={second_cust})
    s2 = race_ledger.send_simulated("store_001", winner, opted_out={first_cust}, unknown_receipt_ids={second_cust})
    assert s1["sent_new"] == 98 and s1["frozen_unknown"] == 1 and s1["external_sent_count"] == 0
    assert s2["sent_new"] == 0 and s2["skipped_duplicate"] == 99

    rep = race_ledger.report_attribution(winner, delivered_count=98, conversions={"U1": 2500, "U2": 2500},
                                         refunded_customers={"U2"}, extra_marketing_cost_cents=0)
    assert rep["net_repurchasers"] == 1 and rep["roi_label"] == "不可计算"


def test_v51_scenario_b_dormant_boundaries_and_deduped_schedule():
    crm = CrmLedger()
    prof = CrmProfileService(crm)
    inbox = ProactiveInbox()
    crm.apply_order_paid("store_001", order_id="O59", channel="微信小程序", external_id="d59", amount_cents=150000, occurred_at="2026-10-27")
    crm.apply_order_paid("store_001", order_id="O60", channel="微信小程序", external_id="d60", amount_cents=150000, occurred_at="2026-10-26")
    crm.apply_order_paid("store_001", order_id="O1K", channel="微信小程序", external_id="d1k", amount_cents=100000, occurred_at="2026-10-26")
    crm.ensure_customer("store_001", "微信小程序", "optout", marketing_opt_in=False)
    crm.apply_order_paid("store_001", order_id="OO", channel="微信小程序", external_id="optout", amount_cents=200000, occurred_at="2026-10-01")

    r1 = run_scenario_b_recall(crm, prof, inbox, business_date="2026-12-25", window_key="2026-W52")
    r2 = run_scenario_b_recall(crm, prof, inbox, business_date="2026-12-25", window_key="2026-W52")
    assert r1["segment"]["count"] == 1
    assert not r1["inbox"]["duplicate"] and r2["inbox"]["duplicate"] is True
    assert r1["external_sent_count"] == 0
