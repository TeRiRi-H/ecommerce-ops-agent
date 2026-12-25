"""End-to-end Scenario A (overstock marketing) and Scenario B (high-value dormant recall)."""
from __future__ import annotations

from typing import Any

from app.modules.campaigns.inbox import ProactiveInbox
from app.modules.campaigns.ledger import CampaignLedger
from app.modules.crm.ledger import CrmLedger
from app.modules.crm.profiles import CrmProfileService


def run_scenario_a_overstock(
    ledger: CampaignLedger,
    *,
    store_id: str = "store_001",
    sku: str = "P102",
    coupon_cents: int = 2000,
    customer_count: int = 100,
) -> dict[str, Any]:
    """Design §3 fixture: 100 pcs, price 120 RMB, cost 75 RMB, budget 3000 RMB, min margin 25%."""
    ledger.seed(store_id, sku, budget_cents=300_000, stock=100)
    customers = [f"C-{i:03d}" for i in range(1, customer_count + 1)]
    return ledger.create_draft(
        store_id,
        name="外套库存积压定向券（场景 A）",
        sku=sku,
        customer_ids=customers,
        price_cents=12_000,
        cost_cents=7_500,
        coupon_cents=coupon_cents,
        budget_cents=300_000,
        fee_cents=0,
        min_margin_pct=25,
        per_customer_limit=1,
    )


def run_scenario_b_recall(
    crm_ledger: CrmLedger,
    profiles: CrmProfileService,
    inbox: ProactiveInbox,
    *,
    store_id: str = "store_001",
    business_date: str = "2026-12-25",
    window_key: str = "2026-W52",
) -> dict[str, Any]:
    """High-value dormant recall: net spend > 1000 RMB in 365d and >= 60 days inactive."""
    seg = profiles.freeze_segment(
        store_id,
        name="高价值沉睡会员召回（场景 B）",
        as_of=business_date,
        min_recency_days=60,
        min_monetary_cents=100_000,
        require_opt_in=True,
    )
    inb = inbox.trigger(
        store_id,
        source="schedule",
        kind="dormant_recall",
        window_key=window_key,
        priority="high",
        reason=f"命中 {seg['count']} 名高价值沉睡会员",
    )
    return {"segment": seg, "inbox": inb, "business_date": business_date, "external_sent_count": 0}
