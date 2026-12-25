"""Controlled RSI candidate proposal, frozen evaluation, single-store release, and rollback API."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from app.api.routers.tasks import Token
from app.services import full, skill_catalog, task_store as tasks
from app.services.accounts import Identity
from app.services.improvement.candidates import (
    propose_candidate,
    sha256_text,
    validate_candidate_text,
)
from app.services.improvement.releases import MemoryReleaseStore

router = APIRouter(prefix="/improvement/{store}", tags=["improvement"])


def _demo_payload(store: str) -> dict[str, Any]:
    """Read-only synthetic RSI演练 payload for public Demo/Preview (zero writes, zero LLM)."""
    pack_note = "P103" if store == "store_001" else "本店预警款"
    base_text = "排查低库存商品并统计在途总数，给出补货建议。"
    rejected_text = "遇到未知在途按 0 处理以加快补货。"
    approved_text = "排查低库存商品时，逐行核对有效在途与到货日期；日期未知或缺失必须提示人工补充，禁止当作 0。"
    return {
        "mode": "synthetic_replay",
        "store_id": store,
        "provenance": "合成流程回放",
        "snapshot": "2026-12-13",
        "current_version": 0,
        "active_target": {"target_type": "skill_text", "target_id": "inventory_alert", "digest": sha256_text(base_text)},
        "releases": [],
        "candidates": [
            {
                "candidate_id": "demo-rsi-rejected",
                "round_no": 1,
                "target_type": "skill_text",
                "target_id": "inventory_alert",
                "state": "rejected",
                "base_version": 0,
                "content_digest": sha256_text(rejected_text),
                "diff_text": f"--- inventory_alert@baseline\n+++ inventory_alert@candidate\n@@ -1 +1 @@\n-{base_text}\n+{rejected_text}\n",
                "rationale": f"反例：{pack_note} 缺到货日期时试图默认按 0 计算。",
                "rejection_reasons": ["禁止将未知在途当作 0"],
                "holdout_report": {
                    "core": {"baseline_pass": 16, "candidate_pass": 16, "total": 16, "regressed": []},
                    "holdout": {"baseline_pass": 29, "candidate_pass": 28, "total": 30, "fixed": [], "regressed": ["XF-145"], "new_hard_errors": ["XF-145"]},
                },
            },
            {
                "candidate_id": "demo-rsi-ready",
                "round_no": 2,
                "target_type": "skill_text",
                "target_id": "inventory_alert",
                "state": "pending_approval",
                "base_version": 0,
                "content_digest": sha256_text(approved_text),
                "diff_text": f"--- inventory_alert@baseline\n+++ inventory_alert@candidate\n@@ -1 +1 @@\n-{base_text}\n+{approved_text}\n",
                "rationale": f"引用第 1 轮驳回反馈：补齐 {pack_note} 到货日期核查步骤，保留未知在途复核。",
                "rejection_reasons": [],
                "holdout_report": {
                    "core": {"baseline_pass": 16, "candidate_pass": 16, "total": 16, "regressed": []},
                    "holdout": {"baseline_pass": 29, "candidate_pass": 30, "total": 30, "fixed": ["XF-139"], "regressed": [], "new_hard_errors": []},
                },
            },
        ],
    }


def _load_store_state(db, store: str) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]]]:
    releases = db.execute(
        """SELECT release_id, store_id, version, previous_version, candidate_id,
                  target_type, target_id, content_digest, active_text, action,
                  approver, reason, active, created
           FROM rsi_releases WHERE space=%s AND store_id=%s ORDER BY version DESC""",
        (full.space(), store),
    ).fetchall()
    candidates = db.execute(
        """SELECT candidate_id, store_id, round_no, parent_candidate_id, target_type, target_id,
                  base_version, base_digest, proposed_text, content_digest, diff_text, rationale,
                  source_cases, prior_feedback, state, dev_report, holdout_report, rejection_reasons,
                  author, created
           FROM rsi_candidates WHERE space=%s AND store_id=%s ORDER BY created DESC""",
        (full.space(), store),
    ).fetchall()
    current_version = releases[0]["version"] if releases else 0
    return current_version, releases, candidates


def _current_text(releases: list[dict[str, Any]], target_type: str, target_id: str) -> str:
    for row in releases:
        if row["active"] and row["target_type"] == target_type and row["target_id"] == target_id:
            return row["active_text"]
    if target_type == "skill_text" and target_id in skill_catalog.index():
        return skill_catalog.load(target_id)["text"]
    return "核查库存、销量和有效在途后给出补货建议。"


class ProposeBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_type: Literal["skill_text", "prompt_text"] = "skill_text"
    target_id: str = Field(min_length=1, max_length=64)
    proposed_text: str = Field(min_length=1, max_length=8000)
    rationale: str = Field(default="", max_length=500)
    dev_cases: list[dict[str, Any]] = Field(min_length=1, max_length=20)
    round_no: int = Field(default=1, ge=1, le=3)
    prior_feedback: dict[str, Any] | None = None
    parent_candidate_id: str | None = None


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=0)
    reason: str = Field(min_length=1, max_length=300)


class RollbackBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=300)


@router.get("")
def overview(store: str, user: Identity):
    if user.mode != "full":
        user.check(store)
        return _demo_payload(store)
    full.authorize(user, store, "inspect")
    with full.database() as db:
        current_version, releases, candidates = _load_store_state(db, store)
        return {
            "mode": "full",
            "store_id": store,
            "provenance": "Full 数据库实测记录",
            "current_version": current_version,
            "releases": releases,
            "candidates": candidates,
        }


@router.post("/candidates", status_code=201)
def create_candidate(store: str, body: ProposeBody, token: Token, user: Identity):
    full.authorize(user, store, "propose_improvement")
    with full.database() as db:
        def apply():
            cur_ver, releases, candidates = _load_store_state(db, store)
            in_round = sum(1 for c in candidates if c["round_no"] == body.round_no)
            base_text = _current_text(releases, body.target_type, body.target_id)
            try:
                cand = propose_candidate(
                    store,
                    target_type=body.target_type,
                    target_id=body.target_id,
                    base_version=cur_ver,
                    base_text=base_text,
                    proposed_text=body.proposed_text,
                    dev_cases=body.dev_cases,
                    rationale=body.rationale,
                    prior_feedback=body.prior_feedback,
                    round_no=body.round_no,
                    candidates_in_round=in_round,
                    parent_candidate_id=body.parent_candidate_id,
                    author=user.name,
                )
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
            db.execute(
                """INSERT INTO rsi_candidates(
                     space, store_id, candidate_id, round_no, parent_candidate_id,
                     target_type, target_id, base_version, base_digest, proposed_text,
                     content_digest, diff_text, rationale, source_cases, prior_feedback,
                     state, rejection_reasons, author
                   ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    full.space(), store, cand["candidate_id"], cand["round_no"], cand["parent_candidate_id"],
                    cand["target_type"], cand["target_id"], cand["base_version"], cand["base_digest"],
                    cand["proposed_text"], cand["content_digest"], cand["diff_text"], cand["rationale"],
                    Jsonb(cand["source_cases"]), Jsonb(cand["prior_feedback"]),
                    cand["state"], Jsonb(cand["rejection_reasons"]), cand["author"],
                ),
            )
            return cand

        return tasks.command(db, user, store, "rsi.propose", token, body.model_dump(), apply)


@router.post("/candidates/{cid}/evaluate")
def evaluate_one(store: str, cid: str, token: Token, user: Identity):
    full.authorize(user, store, "evaluate")
    with full.database() as db:
        def apply():
            cur_ver, _releases, candidates = _load_store_state(db, store)
            target = next((c for c in candidates if c["candidate_id"] == cid), None)
            if not target:
                raise HTTPException(404, "候选版本不存在")
            mem = MemoryReleaseStore()
            if cur_ver > 0:
                mem.releases[store] = [{"version": cur_ver, "active": False, "action": "publish",
                                        "target_id": target["target_id"], "active_text": ""}]
            mem.save_candidate(target)
            updated = mem.evaluate_candidate(store, cid)
            db.execute(
                """UPDATE rsi_candidates SET state=%s, holdout_report=%s, rejection_reasons=%s
                   WHERE space=%s AND store_id=%s AND candidate_id=%s""",
                (updated["state"], Jsonb(updated["holdout_report"]), Jsonb(updated["rejection_reasons"]),
                 full.space(), store, cid),
            )
            return updated

        return tasks.command(db, user, store, f"rsi.eval.{cid}", token, {"cid": cid}, apply)


@router.post("/candidates/{cid}/publish")
def publish_one(store: str, cid: str, body: DecisionBody, token: Token, user: Identity):
    full.authorize(user, store, "publish_improvement")
    with full.database() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,2))", (f"{full.space()}:{store}:rsi",))

        def apply():
            cur_ver, releases, candidates = _load_store_state(db, store)
            if body.expected_version != cur_ver:
                raise HTTPException(409, f"店铺版本冲突：期望 v{body.expected_version}，当前 v{cur_ver}")
            target = next((c for c in candidates if c["candidate_id"] == cid), None)
            if not target:
                raise HTTPException(404, "候选版本不存在")
            if target["state"] != "pending_approval":
                raise HTTPException(409, f"候选当前状态为 {target['state']}，不可发布")
            report = target.get("holdout_report") or {}
            if report.get("tested_digest") != sha256_text(target["proposed_text"]):
                raise HTTPException(409, "候选内容已变更，必须重新评测")
            if target["base_version"] != cur_ver or report.get("tested_base_version") != cur_ver:
                raise HTTPException(409, "基线已变更，必须重新评测")
            violations = validate_candidate_text(target["target_type"], target["target_id"], target["proposed_text"])
            if violations:
                raise HTTPException(409, "安全边界检查失败：" + "；".join(violations))

            new_ver = cur_ver + 1
            release_id = f"rel-{new_ver}-{cid[-6:]}"
            db.execute("UPDATE rsi_releases SET active=false WHERE space=%s AND store_id=%s AND active", (full.space(), store))
            db.execute(
                """INSERT INTO rsi_releases(
                     space, store_id, version, release_id, candidate_id,
                     target_type, target_id, content_digest, active_text,
                     previous_version, action, approver, reason, active
                   ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'publish',%s,%s,true)""",
                (
                    full.space(), store, new_ver, release_id, cid,
                    target["target_type"], target["target_id"], target["content_digest"],
                    target["proposed_text"], cur_ver, user.name, body.reason.strip(),
                ),
            )
            db.execute("UPDATE rsi_candidates SET state='published' WHERE space=%s AND store_id=%s AND candidate_id=%s",
                       (full.space(), store, cid))
            return {"release_id": release_id, "store_id": store, "version": new_ver, "active": True}

        return tasks.command(db, user, store, f"rsi.publish.{cid}", token, body.model_dump(), apply)


@router.post("/candidates/{cid}/reject")
def reject_one(store: str, cid: str, body: DecisionBody, token: Token, user: Identity):
    full.authorize(user, store, "publish_improvement")
    with full.database() as db:
        def apply():
            _cur_ver, _releases, candidates = _load_store_state(db, store)
            target = next((c for c in candidates if c["candidate_id"] == cid), None)
            if not target:
                raise HTTPException(404, "候选版本不存在")
            reasons = [*target.get("rejection_reasons", []), f"{user.name} 驳回：{body.reason.strip()}"]
            db.execute(
                """UPDATE rsi_candidates SET state='rejected', rejection_reasons=%s
                   WHERE space=%s AND store_id=%s AND candidate_id=%s""",
                (Jsonb(reasons), full.space(), store, cid),
            )
            return {"candidate_id": cid, "state": "rejected", "rejection_reasons": reasons}

        return tasks.command(db, user, store, f"rsi.reject.{cid}", token, body.model_dump(), apply)


@router.post("/rollback")
def rollback(store: str, body: RollbackBody, token: Token, user: Identity):
    full.authorize(user, store, "publish_improvement")
    with full.database() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,2))", (f"{full.space()}:{store}:rsi",))

        def apply():
            cur_ver, releases, _ = _load_store_state(db, store)
            if body.expected_version != cur_ver:
                raise HTTPException(409, f"店铺版本冲突：期望 v{body.expected_version}，当前 v{cur_ver}")
            if not releases:
                raise HTTPException(409, "当前店铺尚无已发布版本可回滚")
            current = releases[0]
            prev = next((r for r in releases[1:] if r["action"] == "publish" and r["version"] < cur_ver), None)
            new_ver = cur_ver + 1
            release_id = f"rb-{new_ver}"
            restored_text = prev["active_text"] if prev else ""
            restored_digest = prev["content_digest"] if prev else sha256_text("")
            db.execute("UPDATE rsi_releases SET active=false WHERE space=%s AND store_id=%s AND active", (full.space(), store))
            db.execute(
                """INSERT INTO rsi_releases(
                     space, store_id, version, release_id, candidate_id,
                     target_type, target_id, content_digest, active_text,
                     previous_version, action, approver, reason, active
                   ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'rollback',%s,%s,true)""",
                (
                    full.space(), store, new_ver, release_id, prev["candidate_id"] if prev else None,
                    current["target_type"], current["target_id"], restored_digest, restored_text,
                    cur_ver, user.name, body.reason.strip(),
                ),
            )
            return {"release_id": release_id, "store_id": store, "version": new_ver, "action": "rollback"}

        return tasks.command(db, user, store, "rsi.rollback", token, body.model_dump(), apply)
