"""v2.3 tests covering V57: search projection watermark, revocation, shadow swap, fallback, and off-by-default observability."""
from __future__ import annotations

from app.modules.advanced.observability import AdvancedObservability
from app.modules.advanced.search_projection import BusinessSearchProjection
from app.modules.campaigns.ledger import CampaignLedger
from app.modules.campaigns.scenarios import run_scenario_a_overstock


def test_v57_search_projection_watermark_revocation_shadow_and_fallback():
    proj = BusinessSearchProjection(connected=True)
    assert proj.index_event(store_id="store_001", doc_id="P103", entity="product", version=5, text="水洗直筒工装裤")["accepted"] is True
    # Late stale event MUST NOT overwrite newer version.
    stale = proj.index_event(store_id="store_001", doc_id="P103", entity="product", version=4, text="旧名称")
    assert stale["accepted"] is False and stale["watermark"] == 5

    # Authorization revocation takes effect immediately on read.
    auth_ok = proj.search("store_001", "工装裤", authorized_doc_ids={"P103"}, authoritative_fallback=[])
    auth_revoked = proj.search("store_001", "工装裤", authorized_doc_ids=set(), authoritative_fallback=[])
    assert len(auth_ok["hits"]) == 1 and auth_revoked["hits"] == []

    # Shadow index rebuild and alias swap.
    auth_docs = [{"store_id": "store_001", "doc_id": "P103", "entity": "product", "version": 6, "text": "水洗直筒工装裤 v6"}]
    swapped = proj.rebuild_shadow_and_swap("biz_v2", auth_docs)
    assert swapped["active"] == "biz_v2" and swapped["count"] == 1
    assert proj.search("store_001", "工装裤", authorized_doc_ids={"P103"}, authoritative_fallback=[])["hits"][0]["version"] == 6

    # Disconnected search engine falls back seamlessly to authoritative storage.
    proj.connected = False
    fb = proj.search("store_001", "工装裤", authorized_doc_ids={"P103"}, authoritative_fallback=auth_docs)
    assert fb["source"] == "authoritative_fallback" and len(fb["hits"]) == 1


def test_v57_observability_all_disabled_still_completes_scenario_a_and_no_extra_cost():
    obs = AdvancedObservability(prometheus=False, loki=False, langfuse=False)
    assert obs.emit_loki({"api_key": "sk-secret123456", "msg": "ignored"}) is False
    assert "xingfan_tasks_total 0" in obs.render_prometheus()

    # Scenario A completes cleanly with all Advanced adapters off.
    cmp_ledger = CampaignLedger()
    draft = run_scenario_a_overstock(cmp_ledger, coupon_cents=2000, customer_count=100)
    assert draft["violations"] == []

    # Replay export does not duplicate or increase business counts.
    res = obs.export_langfuse([{"event_id": "lf-1", "store_id": "store_001", "status": "completed"}])
    assert res["enabled"] is False and res["delivered"] == 0

    obs.langfuse_enabled = True
    seen: list[dict] = []
    r1 = obs.export_langfuse([{"event_id": "lf-1", "store_id": "store_001", "status": "completed"}], sender=seen.append)
    r2 = obs.export_langfuse([{"event_id": "lf-1", "store_id": "store_001", "status": "completed"}], sender=seen.append)
    assert r1["delivered"] == 1 and r2["skipped_duplicate"] == 1 and len(seen) == 1
