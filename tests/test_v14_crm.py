"""v1.4 tests covering V39–V42: simulator determinism, CRM ledger idempotency, imports, RFM, and replay."""
from __future__ import annotations

import io
import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.modules.crm.connectors import CrmMcpStub, CrmRestStub, CrmWebhookStub, ChannelStub
from app.modules.crm.imports import CustomerImportStore
from app.modules.crm.ledger import CrmLedger, customer_key
from app.modules.crm.profiles import CrmProfileService
from app.modules.simulator.engine import SimulationEngine, StaleGenerationError
from server import app


def test_v39_simulator_determinism_generation_fence_and_30d_guard():
    a = SimulationEngine("store_001", seed=42, virtual_clock="2026-12-25")
    b = SimulationEngine("store_001", seed=42, virtual_clock="2026-12-25")
    a.generate_seeded_scenario(15)
    b.generate_seeded_scenario(15)
    assert a.digest() == b.digest()

    old_gen = a.generation
    a.reset(reason="clean_replay")
    with pytest.raises(StaleGenerationError):
        a.inject("order.paid", {"order_id": "OLD-1", "amount_cents": 100}, generation=old_gen)
    assert a.ledger == {} and a.metrics["paid_orders"] == 0

    short = SimulationEngine("store_001", seed=42, history_days=30)
    assert short.insufficient_history_for_60d_dormant is True
    with pytest.raises(ValueError, match="不足 60 天"):
        short.inject("customer.dormant", {"external_id": "u1"})


def test_v40_ledger_idempotency_refund_first_partial_full_and_cross_store():
    ledger = CrmLedger(space="test")
    ledger.seed_stock("store_001", "P103", 10)

    # Refund arriving before payment parks in pending_reconciliation.
    r0 = ledger.apply_order_refunded("store_001", order_id="O-PRE", refund_id="R-PRE", refund_cents=2000)
    assert r0["status"] == "pending_reconciliation"
    ledger.apply_order_paid("store_001", order_id="O-PRE", channel="微信小程序", external_id="u1",
                            amount_cents=10000, occurred_at="2026-12-20", sku="P103", qty=2)
    assert ledger.stock[("store_001", "P103")] == 8
    cid1 = customer_key("test", "store_001", "微信小程序", "u1")
    assert ledger.customers[("store_001", cid1)]["points"] == 80  # 10000-2000 = 8000c -> 80 pts

    # Duplicate payment is idempotent.
    dup = ledger.apply_order_paid("store_001", order_id="O-PRE", channel="微信小程序", external_id="u1",
                                  amount_cents=10000, occurred_at="2026-12-20", sku="P103", qty=2)
    assert dup["status"] == "duplicate" and ledger.stock[("store_001", "P103")] == 8

    # Partial refund then full refund clears remaining points and forbids over-refund.
    ledger.apply_order_refunded("store_001", order_id="O-PRE", refund_id="R-2", refund_cents=3000)
    assert ledger.customers[("store_001", cid1)]["points"] == 50
    with pytest.raises(ValueError, match="退款超额"):
        ledger.apply_order_refunded("store_001", order_id="O-PRE", refund_id="R-OVER", refund_cents=5001)
    ledger.apply_order_refunded("store_001", order_id="O-PRE", refund_id="R-3", refund_cents=5000)
    assert ledger.customers[("store_001", cid1)]["points"] == 0

    # Cross-store same external_id stays strictly separate.
    ledger.apply_order_paid("store_002", order_id="O-S2", channel="微信小程序", external_id="u1",
                            amount_cents=5000, occurred_at="2026-12-20")
    cid2 = customer_key("test", "store_002", "微信小程序", "u1")
    assert cid1 != cid2 and ledger.customers[("store_002", cid2)]["points"] == 50

    # Missing identity goes only into anonymous aggregate.
    anon = ledger.apply_order_paid("store_001", order_id="O-ANON", channel="抖音小店", external_id=None,
                                   amount_cents=4000, occurred_at="2026-12-20")
    assert anon["status"] == "anonymous_aggregated"
    assert ledger.anonymous_summary["store_001"]["gmv_cents"] == 4000


def test_v42_imports_csv_xlsx_and_disconnected_external_stubs():
    ledger = CrmLedger()
    store = CustomerImportStore(ledger)

    # Wrong store / duplicate key batch must fail and never activate.
    bad_csv = "store,channel,external_id,name,opt_in\nstore_002,抖音小店,u1,错店,1\n".encode("utf-8")
    bad_prev = store.preview("store_001", bad_csv, "bad.csv")
    assert not bad_prev["valid"] and len(bad_prev["errors"]) == 1
    with pytest.raises(ValueError, match="失败批次"):
        store.activate("store_001", bad_prev["version"])

    # Valid XLSX batch activates once; repeat activate does not duplicate customers.
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["store", "channel", "external_id", "name", "opt_in"])
    ws.append(["store_001", "微信小程序", "x1", "测试甲", "1"])
    ws.append(["store_001", "抖音小店", "x2", "测试乙", "0"])
    buf = io.BytesIO()
    wb.save(buf)
    prev = store.preview("store_001", buf.getvalue(), "customers.xlsx")
    assert prev["valid"] and prev["row_count"] == 2
    act1 = store.activate("store_001", prev["version"])
    act2 = store.activate("store_001", prev["version"], previous=prev["version"])
    assert act1["imported"] == 2 and act2["duplicate"] is True
    assert len(ledger.store_customers("store_001")) == 2

    for stub_cls in (CrmMcpStub, CrmRestStub, CrmWebhookStub, ChannelStub):
        with pytest.raises(ConnectionError, match="禁止混入模拟数据"):
            stub_cls(connected=False).fetch("store_001", "ext-1")


def test_v41_rfm_boundaries_frozen_segment_and_replay_100_orders():
    ledger = CrmLedger()
    prof = CrmProfileService(ledger)
    # 59 days (active), 60 days > 1000 RMB (dormant high value), 60 days == 1000 RMB (excluded by >1000).
    ledger.apply_order_paid("store_001", order_id="O59", channel="微信小程序", external_id="u59",
                            amount_cents=150000, occurred_at="2026-10-27")
    ledger.apply_order_paid("store_001", order_id="O60H", channel="微信小程序", external_id="u60h",
                            amount_cents=100001, occurred_at="2026-10-26")
    ledger.apply_order_paid("store_001", order_id="O60E", channel="微信小程序", external_id="u60e",
                            amount_cents=100000, occurred_at="2026-10-26")

    seg = prof.freeze_segment("store_001", name="高价值沉睡", as_of="2026-12-25",
                              min_recency_days=60, min_monetary_cents=100000)
    assert seg["count"] == 1
    cid_59 = customer_key("default", "store_001", "微信小程序", "u59")
    prof.add_tag("store_001", cid_59, value="VIP", source="manual", actor="op")
    # Updating tags must NOT mutate frozen segment snapshot.
    assert prof.get_segment("store_001", seg["segment_id"])["customer_ids"] == seg["customer_ids"]

    # Replay 100 payments twice with duplicate delivery.
    sim = SimulationEngine("store_003", seed=99, virtual_clock="2026-12-25")
    evs = sim.generate_seeded_scenario(100)
    rep_ledger = CrmLedger()
    rep_ledger.seed_stock("store_003", "P103", 500)
    for ev in evs + evs:
        p = ev["payload"]
        rep_ledger.apply_order_paid("store_003", order_id=p["order_id"], channel=p["channel"],
                                    external_id=p["external_id"], amount_cents=p["amount_cents"],
                                    occurred_at=p["occurred_at"], sku=p["sku"], qty=p["qty"])
    assert len(rep_ledger.orders) == 100


def test_crm_preview_visitor_read_only(monkeypatch):
    monkeypatch.setattr(get_settings(), "environment", "production")
    with TestClient(app, client=("preview-crm", 50000)) as client:
        assert client.get("/api/crm/store_001/overview").status_code == 200
        assert client.post("/api/crm/store_001/segments", json={"name": "test"}).status_code == 403
        assert client.post("/api/simulations/store_001/reset").status_code == 403
