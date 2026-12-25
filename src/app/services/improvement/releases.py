"""Frozen holdout acceptance, atomic per-store release pointers, and rollback."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from app.services.evaluation.scoring import compare_reports, load_manifest, run_benchmark
from app.services.improvement.candidates import sha256_text, validate_candidate_text


class ReleaseConflict(HTTPException):
    def __init__(self, detail: str) -> None:
        super().__init__(status_code=409, detail=detail)


class MemoryReleaseStore:
    """Thread-safe in-memory release store for isolated tests and Demo simulation."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.candidates: dict[tuple[str, str], dict[str, Any]] = {}
        self.releases: dict[str, list[dict[str, Any]]] = {}

    def current_release(self, store_id: str) -> dict[str, Any] | None:
        history = self.releases.get(store_id, [])
        for row in reversed(history):
            if row["active"]:
                return row
        return None

    def current_version(self, store_id: str) -> int:
        history = self.releases.get(store_id, [])
        return history[-1]["version"] if history else 0

    def list_releases(self, store_id: str) -> list[dict[str, Any]]:
        return list(reversed(self.releases.get(store_id, [])))

    def list_candidates(self, store_id: str) -> list[dict[str, Any]]:
        return [c for (sid, _), c in self.candidates.items() if sid == store_id]

    def save_candidate(self, candidate: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.candidates[(candidate["store_id"], candidate["candidate_id"])] = dict(candidate)
            return dict(candidate)

    def get_candidate(self, store_id: str, candidate_id: str) -> dict[str, Any]:
        item = self.candidates.get((store_id, candidate_id))
        if not item:
            raise HTTPException(404, "候选版本不存在")
        return dict(item)

    def active_overrides(self, store_id: str) -> dict[str, str]:
        cur = self.current_release(store_id)
        if not cur or not cur["active_text"]:
            return {}
        return {cur["target_id"]: cur["active_text"]}

    def evaluate_candidate(
        self,
        store_id: str,
        candidate_id: str,
        *,
        manifest: dict[str, Any] | None = None,
        baseline_report: dict[str, Any] | None = None,
        candidate_report: dict[str, Any] | None = None,
        core_baseline: dict[str, Any] | None = None,
        core_candidate: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Run independent frozen acceptance gates on legacy 16 baseline + isolated holdout."""
        with self._lock:
            cand = self.candidates.get((store_id, candidate_id))
            if not cand:
                raise HTTPException(404, "候选版本不存在")
            if cand["state"] == "rejected":
                raise ReleaseConflict("已驳回的候选版本不可直接复测或发布")

            data = manifest if manifest is not None else load_manifest()
            reasons: list[str] = []
            violations = validate_candidate_text(cand["target_type"], cand["target_id"], cand["proposed_text"])
            if violations:
                reasons.extend(violations)
            if sha256_text(cand["proposed_text"]) != cand["content_digest"]:
                reasons.append("候选内容哈希不匹配，可能已被篡改")
            if cand["base_version"] != self.current_version(store_id):
                reasons.append("当前店铺基线版本已变化，需要基于最新基线重测")

            # Legacy 16 core cases must be complete and show zero regressions.
            core_ids = [c["id"] for c in data.get("cases", []) if c.get("legacy_core")]
            if core_baseline is None:
                core_baseline = run_benchmark(mode="rules", manifest_data=data)
            if core_candidate is None:
                core_candidate = run_benchmark(
                    mode="rules",
                    manifest_data=data,
                    skill_overrides={cand["target_id"]: cand["proposed_text"]},
                )
            core_cmp = compare_reports(
                core_baseline, core_candidate, data,
                expected_ids=core_ids, require_improvement=False,
            )
            if not core_cmp["gate_passed"]:
                reasons.extend("旧 16 题基线：" + r for r in core_cmp["block_reasons"])

            # Isolated holdout set must fix >=1 failure with 0 new hard errors.
            hold_ids = [c["id"] for c in data.get("cases", []) if c.get("split") == "holdout"]
            base_rep = baseline_report if baseline_report is not None else core_baseline
            cand_rep = candidate_report if candidate_report is not None else core_candidate
            hold_cmp = compare_reports(
                base_rep, cand_rep, data,
                expected_ids=hold_ids, require_improvement=True,
            )
            if not hold_cmp["gate_passed"]:
                reasons.extend("独立验收集：" + r for r in hold_cmp["block_reasons"])

            cand["holdout_report"] = {
                "core": core_cmp,
                "holdout": hold_cmp,
                "tested_digest": cand["content_digest"],
                "tested_base_version": cand["base_version"],
                "dataset_digest": core_baseline.get("dataset_digest", ""),
            }
            cand["rejection_reasons"] = reasons
            cand["state"] = "pending_approval" if not reasons else "rejected"
            return dict(cand)

    def publish_candidate(
        self,
        store_id: str,
        candidate_id: str,
        *,
        expected_version: int,
        approver: str,
        reason: str,
    ) -> dict[str, Any]:
        if not reason.strip():
            raise HTTPException(422, "批准发布必须填写理由")
        with self._lock:
            cur_ver = self.current_version(store_id)
            if expected_version != cur_ver:
                raise ReleaseConflict(f"店铺版本冲突：期望 v{expected_version}，当前 v{cur_ver}")
            cand = self.candidates.get((store_id, candidate_id))
            if not cand:
                raise HTTPException(404, "候选版本不存在")
            if cand["state"] != "pending_approval":
                raise ReleaseConflict(f"候选当前状态为 {cand['state']}，不可发布")
            report = cand.get("holdout_report") or {}
            if report.get("tested_digest") != sha256_text(cand["proposed_text"]):
                raise ReleaseConflict("候选内容在评测后发生变更，必须重新测试")
            if cand["base_version"] != cur_ver or report.get("tested_base_version") != cur_ver:
                raise ReleaseConflict("当前店铺基线版本已变化，必须重新测试")

            history = self.releases.setdefault(store_id, [])
            for row in history:
                row["active"] = False
            new_ver = cur_ver + 1
            release = {
                "release_id": "rel-" + uuid4().hex[:10],
                "store_id": store_id,
                "version": new_ver,
                "previous_version": cur_ver,
                "candidate_id": candidate_id,
                "target_type": cand["target_type"],
                "target_id": cand["target_id"],
                "content_digest": cand["content_digest"],
                "active_text": cand["proposed_text"],
                "action": "publish",
                "approver": approver,
                "reason": reason.strip(),
                "active": True,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            history.append(release)
            cand["state"] = "published"
            return dict(release)

    def reject_candidate(
        self, store_id: str, candidate_id: str, *, approver: str, reason: str
    ) -> dict[str, Any]:
        if not reason.strip():
            raise HTTPException(422, "驳回候选必须填写理由")
        with self._lock:
            cand = self.candidates.get((store_id, candidate_id))
            if not cand:
                raise HTTPException(404, "候选版本不存在")
            cand["state"] = "rejected"
            cand["rejection_reasons"] = [*cand.get("rejection_reasons", []), f"{approver} 驳回：{reason.strip()}"]
            return dict(cand)

    def rollback_store(
        self, store_id: str, *, expected_version: int, approver: str, reason: str
    ) -> dict[str, Any]:
        if not reason.strip():
            raise HTTPException(422, "回滚必须填写理由")
        with self._lock:
            history = self.releases.setdefault(store_id, [])
            cur_ver = history[-1]["version"] if history else 0
            if expected_version != cur_ver:
                raise ReleaseConflict(f"店铺版本冲突：期望 v{expected_version}，当前 v{cur_ver}")
            if not history:
                raise ReleaseConflict("当前店铺尚无已发布版本可回滚")
            current = history[-1]
            # Restore the previous approved target text (or empty baseline if rolling back v1).
            prev_release = next(
                (r for r in reversed(history[:-1]) if r["action"] == "publish" and r["version"] < current["version"]),
                None,
            )
            for row in history:
                row["active"] = False
            new_ver = cur_ver + 1
            restored_text = prev_release["active_text"] if prev_release else ""
            restored_digest = prev_release["content_digest"] if prev_release else sha256_text("")
            entry = {
                "release_id": "rel-" + uuid4().hex[:10],
                "store_id": store_id,
                "version": new_ver,
                "previous_version": cur_ver,
                "candidate_id": prev_release["candidate_id"] if prev_release else None,
                "target_type": current["target_type"],
                "target_id": current["target_id"],
                "content_digest": restored_digest,
                "active_text": restored_text,
                "action": "rollback",
                "approver": approver,
                "reason": reason.strip(),
                "active": True,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            history.append(entry)
            return dict(entry)
