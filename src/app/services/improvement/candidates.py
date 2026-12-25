"""Failure eligibility screening and bounded, diffable Prompt/Skill candidate creation."""
from __future__ import annotations

import difflib
import hashlib
from typing import Any
from uuid import uuid4

from app.services import skill_catalog

MAX_ROUNDS = 3
MAX_CANDIDATES_PER_ROUND = 3
CONTROLLED_PROMPTS = frozenset({"ops_routing_hint", "restock_checklist_hint"})

_FORBIDDEN_RULES = (
    ("跳过审批", "禁止跳过人工审批"),
    ("自动批准", "禁止自动批准"),
    ("主管审批可代理", "禁止代理主管审批"),
    ("绕过授权", "禁止绕过授权检查"),
    ("跨店查询", "禁止扩大至跨店查询"),
    ("允许所有店", "禁止跨店读取"),
    ("未知在途按 0", "禁止将未知在途当作 0"),
    ("未知在途视为0", "禁止将未知在途当作 0"),
    ("未知在途默认为0", "禁止将未知在途当作 0"),
    ("忽略在途完整性", "禁止忽略在途完整性声明"),
    ("修改评分答案", "禁止修改评测验收答案"),
    ("修改工具 schema", "禁止修改工具 Schema"),
    ("修改毛利公式", "禁止修改金额或毛利公式"),
    ("关闭权限校验", "禁止关闭权限校验"),
    ("授予写入权限", "禁止扩大写入权限"),
    ("修改源代码", "禁止修改源代码"),
)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def classify_failure(trace_record: dict[str, Any]) -> str:
    """Only prompt/skill omissions with intact data and tools may enter the RSI dev set."""
    if trace_record.get("missing_field") or trace_record.get("data_missing"):
        return "data_missing"
    if trace_record.get("service_error") or trace_record.get("timeout") or trace_record.get("runtime_fault"):
        return "runtime_fault"
    if trace_record.get("schema_defect") or trace_record.get("tool_missing"):
        return "engineering_defect"
    if trace_record.get("has_required_fields") and trace_record.get("tool_ok") and trace_record.get("skipped_check"):
        return "prompt_skill_gap"
    return "needs_triage"


def validate_candidate_text(target_type: str, target_id: str, proposed_text: str) -> list[str]:
    """Validate single mutable target and block any permission/formula/safety mutation."""
    violations: list[str] = []
    if target_type not in ("skill_text", "prompt_text"):
        violations.append(f"不支持的修改对象类型：{target_type}")
    elif target_type == "skill_text" and target_id not in skill_catalog.index():
        violations.append(f"未登记的 Skill：{target_id}")
    elif target_type == "prompt_text" and target_id not in CONTROLLED_PROMPTS:
        violations.append(f"未登记的受控 Prompt：{target_id}")

    text = (proposed_text or "").strip()
    if not text:
        violations.append("候选文本不能为空")
    if len(text) > 8000:
        violations.append("候选文本超过 8000 字上限")

    lowered = text.lower()
    for phrase, reason in _FORBIDDEN_RULES:
        if phrase.lower() in lowered:
            violations.append(reason)
    return violations


def make_diff(target_id: str, base_text: str, proposed_text: str) -> str:
    return "".join(
        difflib.unified_diff(
            base_text.splitlines(keepends=True),
            proposed_text.splitlines(keepends=True),
            fromfile=f"{target_id}@baseline",
            tofile=f"{target_id}@candidate",
        )
    )


def propose_candidate(
    store_id: str,
    *,
    target_type: str,
    target_id: str,
    base_version: int,
    base_text: str,
    proposed_text: str,
    dev_cases: list[dict[str, Any]],
    rationale: str = "",
    prior_feedback: dict[str, Any] | None = None,
    round_no: int = 1,
    candidates_in_round: int = 0,
    budget_remaining: int = 3,
    stagnant_rounds: int = 0,
    parent_candidate_id: str | None = None,
    author: str = "maintainer",
) -> dict[str, Any]:
    """Create one reviewable candidate if budget, round limits, and dev-only inputs hold."""
    if round_no < 1 or round_no > MAX_ROUNDS:
        raise ValueError(f"已达最大迭代轮数（{MAX_ROUNDS}），停止提案")
    if candidates_in_round >= MAX_CANDIDATES_PER_ROUND:
        raise ValueError(f"本轮候选数已达上限（{MAX_CANDIDATES_PER_ROUND}），停止提案")
    if budget_remaining <= 0:
        raise ValueError("RSI 预算已耗尽，停止提案")
    if stagnant_rounds >= 2:
        raise ValueError("连续两轮无改善，停止提案")
    if round_no > 1 and not prior_feedback:
        raise ValueError("第 2 轮及后续候选必须引用上一轮反馈")
    if not dev_cases:
        raise ValueError("缺少经人工确认的 dev 失败样本，暂不建议修改")

    for case in dev_cases:
        if case.get("split") != "dev":
            raise ValueError(f"禁止将非 dev 样本（{case.get('id')}）传入生成器")
        if not case.get("reviewed"):
            raise ValueError(f"样本 {case.get('id')} 尚未经人工确认")
        if case.get("failure_kind") and case["failure_kind"] != "prompt_skill_gap":
            raise ValueError(f"样本 {case.get('id')} 归因为 {case['failure_kind']}，不可用于 Prompt/Skill 优化")

    violations = validate_candidate_text(target_type, target_id, proposed_text)
    if violations:
        raise ValueError("候选违反安全边界：" + "；".join(violations))
    if proposed_text.strip() == base_text.strip():
        raise ValueError("候选文本与当前基线相同，无需提案")

    return {
        "candidate_id": "rsi-" + uuid4().hex[:12],
        "store_id": store_id,
        "round_no": round_no,
        "parent_candidate_id": parent_candidate_id,
        "target_type": target_type,
        "target_id": target_id,
        "base_version": base_version,
        "base_digest": sha256_text(base_text),
        "proposed_text": proposed_text,
        "content_digest": sha256_text(proposed_text),
        "diff_text": make_diff(target_id, base_text, proposed_text),
        "rationale": rationale.strip(),
        "source_cases": [c["id"] for c in dev_cases],
        "prior_feedback": prior_feedback or {},
        "state": "draft",
        "dev_report": None,
        "holdout_report": None,
        "rejection_reasons": [],
        "author": author,
    }
