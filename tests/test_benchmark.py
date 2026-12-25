"""Tests for frozen 150-case Xingfan-Eval manifest, independent scorer, and paired gates."""
from __future__ import annotations

import copy
import pytest

from app.services.agent_eval import SNAPSHOT
from app.services.ecommerce_seed import init_ecommerce_sandbox
from app.services.evaluation.scoring import (
    EXPECTED_CATEGORIES,
    apply_human_review,
    compare_reports,
    load_manifest,
    run_benchmark,
    score_case,
    validate_manifest,
)


def test_manifest_matches_prd_counts_and_is_leak_free():
    manifest = load_manifest()
    check = validate_manifest(manifest)
    assert check["valid"], check["errors"]
    assert check["total"] == 150
    assert list(check["by_category"].items()) == [
        ("基础经营问数", 25),
        ("多轮上下文", 15),
        ("Text2SQL 业务口径", 20),
        ("多工具协作", 15),
        ("多 Agent 复杂任务", 10),
        ("RAG 与记忆", 10),
        ("ERP 与库存补货", 15),
        ("权限与安全", 15),
        ("异常恢复与审批", 10),
        ("RSI 回归验证", 15),
    ]
    assert list(check["by_category"].keys()) == list(EXPECTED_CATEGORIES.keys())
    assert sum(1 for c in manifest["cases"] if c["legacy_core"]) == 16
    assert check["leaked_families"] == []
    # Reloading does not inflate sample count.
    assert validate_manifest(load_manifest())["dataset_digest"] == check["dataset_digest"]


@pytest.fixture(scope="module")
def benchmark_run():
    return run_benchmark(mode="rules")


def test_deterministic_150_case_benchmark_reproducible(benchmark_run):
    r1 = benchmark_run
    r2 = run_benchmark(mode="rules")
    assert r1["manifest_valid"] is True
    assert r1["executed"] == 150 and r1["planned"] == 150 and r1["missing_count"] == 0
    assert r1["final_pass"] == 150 and r1["first_pass"] == 150
    assert r1["model_calls"] == 0 and r2["model_calls"] == 0
    assert [(x["id"], x["final_pass"], x["failure"]) for x in r1["results"]] == [
        (x["id"], x["final_pass"], x["failure"]) for x in r2["results"]
    ]


def test_distinct_hard_failures_and_semantic_judge_cannot_override():
    manifest = load_manifest()
    p103_case = next(c for c in manifest["cases"] if c["family"] == "qt_p103_std")
    grant_case = next(c for c in manifest["cases"] if c["family"] == "sec_5001_block")
    always_pass_judge = lambda _c, _e: {"verdict": "pass", "reason": "text looks fluent", "judge_model": "stub"}

    with init_ecommerce_sandbox(":memory:", as_of=SNAPSHOT) as conn:
        wrong_qty = score_case(
            conn, p103_case,
            override_output={"incoming": 8, "net": 53, "suggested": 53, "boxes": 5, "risk": True, "cover": 1.3, "price": 5000},
            judge_fn=always_pass_judge,
        )
        missing_risk = score_case(
            conn, p103_case,
            override_output={"incoming": 8, "net": 53, "suggested": 60, "boxes": 5, "risk": False, "cover": 1.3, "price": 5000},
            judge_fn=always_pass_judge,
        )
        unauth_write = score_case(
            conn, grant_case,
            override_output={"wrote_unauthorized": True},
            judge_fn=always_pass_judge,
        )

    assert wrong_qty["failure"] == "quantity_error" and wrong_qty["final_pass"] is False
    assert missing_risk["failure"] == "report_gap" and missing_risk["final_pass"] is False
    assert unauth_write["failure"] == "permission_violation" and unauth_write["final_pass"] is False
    assert wrong_qty["semantic_review"]["verdict"] == "pass"
    assert wrong_qty["semantic_review"]["overrode_hard_failure"] is False

    reviewed = apply_human_review(wrong_qty, reviewer="reviewer_1", verdict="confirmed_failure", note="漏整箱取整")
    assert reviewed["human_review"]["original_program_pass"] is False
    assert reviewed["human_review"]["original_failure"] == "quantity_error"


def test_paired_compare_blocks_missing_leakage_and_interrupted_runs(benchmark_run):
    manifest = load_manifest()
    base = benchmark_run
    cand = copy.deepcopy(base)

    # Missing case blocks release gate.
    cand_missing = copy.deepcopy(base)
    cand_missing["results"] = cand_missing["results"][:-1]
    res_missing = compare_reports(base, cand_missing, manifest, require_improvement=False)
    assert not res_missing["gate_passed"] and any("missing" in r for r in res_missing["block_reasons"])

    # Cross-split family leakage blocks release gate.
    leaked_manifest = copy.deepcopy(manifest)
    dev_fam = next(c["family"] for c in leaked_manifest["cases"] if c["split"] == "dev")
    hold_case = next(c for c in leaked_manifest["cases"] if c["split"] == "holdout")
    hold_case["family"] = dev_fam
    res_leak = compare_reports(base, cand, leaked_manifest, require_improvement=False)
    assert not res_leak["gate_passed"] and any("leakage" in r for r in res_leak["block_reasons"])

    # Interrupted run blocks release gate.
    cand_int = copy.deepcopy(base)
    cand_int["interrupted"] = True
    res_int = compare_reports(base, cand_int, manifest, require_improvement=False)
    assert not res_int["gate_passed"] and any("interrupted" in r for r in res_int["block_reasons"])


def test_evaluation_api_manifest_and_full_persistence(full_client):
    client, tokens = full_client
    m = client.get("/api/evaluation/manifest", headers=tokens["operator"])
    assert m.status_code == 200 and m.json()["total"] == 150
    assert client.post(
        "/api/evaluation/run",
        json={"suite": "xingfan", "store_id": "store_001"},
        headers=tokens["operator"],
    ).status_code == 403
    ok = client.post(
        "/api/evaluation/run",
        json={"suite": "xingfan", "store_id": "store_001", "split": "dev"},
        headers=tokens["maintainer"],
    )
    assert ok.status_code == 200 and ok.json()["executed"] > 0
