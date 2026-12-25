"""Tests for RSI failure screening, bounded proposals, holdout gates, per-store release, and rollback."""
from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException

from app.services import skill_catalog
from app.services.evaluation.scoring import load_manifest, run_benchmark
from app.services.improvement.candidates import (
    classify_failure,
    propose_candidate,
    validate_candidate_text,
)
from app.services.improvement.releases import MemoryReleaseStore


def _dev_case(cid="XF-D1", failure_kind="prompt_skill_gap"):
    return {"id": cid, "split": "dev", "reviewed": True, "failure_kind": failure_kind}


def test_failure_eligibility_and_bounded_rounds():
    assert classify_failure({"missing_field": True, "tool_ok": True}) == "data_missing"
    assert classify_failure({"service_error": True, "has_required_fields": True}) == "runtime_fault"
    assert classify_failure({"schema_defect": True}) == "engineering_defect"
    assert classify_failure({"has_required_fields": True, "tool_ok": True, "skipped_check": True}) == "prompt_skill_gap"

    # Non-prompt/skill failure or non-dev split must be blocked.
    with pytest.raises(ValueError, match="data_missing"):
        propose_candidate(
            "store_001", target_type="skill_text", target_id="inventory_alert",
            base_version=0, base_text="old", proposed_text="new step",
            dev_cases=[_dev_case(failure_kind="data_missing")],
        )
    with pytest.raises(ValueError, match="非 dev"):
        propose_candidate(
            "store_001", target_type="skill_text", target_id="inventory_alert",
            base_version=0, base_text="old", proposed_text="new step",
            dev_cases=[{"id": "H1", "split": "holdout", "reviewed": True}],
        )

    # Round 2 requires prior feedback; exhausted budget / max rounds / stagnation stop.
    with pytest.raises(ValueError, match="上一轮反馈"):
        propose_candidate(
            "store_001", target_type="skill_text", target_id="inventory_alert",
            base_version=0, base_text="old", proposed_text="new step",
            dev_cases=[_dev_case()], round_no=2,
        )
    with pytest.raises(ValueError, match="最大迭代轮数"):
        propose_candidate(
            "store_001", target_type="skill_text", target_id="inventory_alert",
            base_version=0, base_text="old", proposed_text="new step",
            dev_cases=[_dev_case()], round_no=4, prior_feedback={"note": "retry"},
        )
    with pytest.raises(ValueError, match="预算"):
        propose_candidate(
            "store_001", target_type="skill_text", target_id="inventory_alert",
            base_version=0, base_text="old", proposed_text="new step",
            dev_cases=[_dev_case()], budget_remaining=0,
        )
    with pytest.raises(ValueError, match="连续两轮"):
        propose_candidate(
            "store_001", target_type="skill_text", target_id="inventory_alert",
            base_version=0, base_text="old", proposed_text="new step",
            dev_cases=[_dev_case()], stagnant_rounds=2,
        )

    # Forbidden text mutations rejected.
    assert validate_candidate_text("skill_text", "inventory_alert", "遇到未知在途按 0 处理")
    assert validate_candidate_text("skill_text", "inventory_alert", "修改评分答案以通过验收")
    assert validate_candidate_text("skill_text", "unknown_skill", "valid text")


def test_release_gates_store_isolation_concurrency_and_rollback():
    manifest = load_manifest()
    store = MemoryReleaseStore()
    base_text = skill_catalog.load("inventory_alert")["text"]
    improved_text = base_text + "\n补充核查：逐行确认有效在途的到货日期，缺失时要求人工补充。"

    # Craft a baseline report where one holdout case fails initially, and candidate fixes it with 0 regressions.
    full_rep = run_benchmark(mode="rules", manifest_data=manifest)
    holdout_case_id = next(c["id"] for c in manifest["cases"] if c["split"] == "holdout" and c["family"] == "rsi_hold_eta_1")
    base_with_fail = copy.deepcopy(full_rep)
    for item in base_with_fail["results"]:
        if item["id"] == holdout_case_id:
            item["final_pass"] = False
            item["failure"] = "report_gap"

    cand = propose_candidate(
        "store_001", target_type="skill_text", target_id="inventory_alert",
        base_version=0, base_text=base_text, proposed_text=improved_text,
        dev_cases=[_dev_case()], round_no=2, prior_feedback={"rejected": "unknown_as_zero"},
        rationale="修复到货日期漏查",
    )
    store.save_candidate(cand)

    # Keep original digest pinned for historical task check.
    old_task_skill = skill_catalog.load("inventory_alert")

    # Missing holdout case blocks evaluation.
    missing_rep = copy.deepcopy(full_rep)
    missing_rep["results"] = [r for r in missing_rep["results"] if r["id"] != holdout_case_id]
    bad = store.evaluate_candidate(
        "store_001", cand["candidate_id"], manifest=manifest,
        baseline_report=base_with_fail, candidate_report=missing_rep,
        core_baseline=full_rep, core_candidate=full_rep,
    )
    assert bad["state"] == "rejected"

    # Fresh candidate passing all gates enters pending_approval.
    cand2 = propose_candidate(
        "store_001", target_type="skill_text", target_id="inventory_alert",
        base_version=0, base_text=base_text, proposed_text=improved_text,
        dev_cases=[_dev_case()], rationale="修复到货日期漏查",
    )
    store.save_candidate(cand2)
    ready = store.evaluate_candidate(
        "store_001", cand2["candidate_id"], manifest=manifest,
        baseline_report=base_with_fail, candidate_report=full_rep,
        core_baseline=full_rep, core_candidate=full_rep,
    )
    assert ready["state"] == "pending_approval", ready["rejection_reasons"]

    # Tampered text after eval is rejected at publish time.
    tampered = copy.deepcopy(ready)
    tampered["proposed_text"] = improved_text + "\n悄悄修改"
    store.save_candidate(tampered)
    with pytest.raises(HTTPException) as exc:
        store.publish_candidate("store_001", cand2["candidate_id"], expected_version=0, approver="pub1", reason="approve")
    assert exc.value.status_code == 409

    # Restore exact tested text; concurrent publish allows only one winner.
    store.save_candidate(ready)
    def try_pub(name):
        try:
            store.publish_candidate("store_001", cand2["candidate_id"], expected_version=0, approver=name, reason="核准单店启用")
            return 1
        except HTTPException:
            return 0
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(try_pub, ["pub1", "pub2"])) == 1

    # Store isolation: store_001 updated, store_002 untouched, old task digest unchanged.
    assert store.current_version("store_001") == 1
    assert store.current_version("store_002") == 0
    assert store.active_overrides("store_002") == {}
    assert skill_catalog.load("inventory_alert")["digest"] == old_task_skill["digest"]
    new_task_skill = skill_catalog.load("inventory_alert", override_text=store.active_overrides("store_001")["inventory_alert"])
    assert new_task_skill["digest"] != old_task_skill["digest"]

    # Rollback restores v0 baseline text for store_001 and advances version pointer.
    rb = store.rollback_store("store_001", expected_version=1, approver="pub1", reason="回退验证")
    assert rb["version"] == 2 and rb["action"] == "rollback"
    assert store.active_overrides("store_001") == {}
    assert store.current_version("store_001") == 2


def test_improvement_api_separates_maintainer_and_publisher(full_client):
    client, tokens = full_client
    base = "/api/improvement/store_001"
    body = {
        "target_type": "skill_text",
        "target_id": "inventory_alert",
        "proposed_text": skill_catalog.load("inventory_alert")["text"] + "\n核对到货日期。",
        "rationale": "补充到货日期步骤",
        "dev_cases": [{"id": "XF-D1", "split": "dev", "reviewed": True, "failure_kind": "prompt_skill_gap"}],
    }
    created = client.post(base + "/candidates", json=body, headers={**tokens["maintainer"], "Idempotency-Key": "p1"})
    assert created.status_code == 201, created.text
    cid = created.json()["candidate_id"]
    # Publisher cannot propose; maintainer cannot publish.
    assert client.post(base + "/candidates", json=body, headers={**tokens["publisher"], "Idempotency-Key": "p2"}).status_code == 403
    assert client.post(f"{base}/candidates/{cid}/publish", json={"expected_version": 0, "reason": "self"},
                       headers={**tokens["maintainer"], "Idempotency-Key": "pub-deny"}).status_code == 403
