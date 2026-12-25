"""Build sanitized local task traces separating parallel active time from waits."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from app.services import full

SENSITIVE_KEYS = frozenset({
    "api_key", "apikey", "authorization", "auth", "cookie", "set-cookie",
    "secret", "password", "credential", "token_secret", "access_token",
    "private_reasoning", "reasoning", "reasoning_content", "chain_of_thought",
    "raw_messages", "messages", "headers", "x-llm-api-key", "x-api-key",
})
WAITING_STATES = frozenset({
    "waiting_approval", "waiting_input", "waiting_supply", "waiting_submit",
})
_SECRET_PATTERNS = (
    (re.compile(r"sk-[A-Za-z0-9_\-]{6,}"), "sk-***"),
    (re.compile(r"(?i)Bearer\s+[A-Za-z0-9._\-]{8,}"), "Bearer ***"),
)


def _redact_text(value: str) -> str:
    text = value
    for pattern, repl in _SECRET_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def sanitize_trace(obj: Any) -> Any:
    """Recursively strip credentials, headers, raw completions, and private reasoning."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).lower() in SENSITIVE_KEYS:
                continue
            cleaned[k] = sanitize_trace(v)
        return cleaned
    if isinstance(obj, (list, tuple)):
        return [sanitize_trace(item) for item in obj]
    if isinstance(obj, str):
        return _redact_text(obj)
    if isinstance(obj, datetime):
        return obj.astimezone(timezone.utc).isoformat()
    return obj


def _parse_ts_ms(raw: Any) -> int | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        dt = raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    if isinstance(raw, (int, float)):
        return int(raw)
    if isinstance(raw, str):
        text = raw.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return None
        if not dt.tzinfo:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    return None


def merge_active_ms(intervals: list[tuple[int, int]]) -> int:
    """Merge overlapping [start_ms, end_ms] intervals so parallel runs do not double-count."""
    valid = sorted((s, e) for s, e in intervals if e > s)
    if not valid:
        return 0
    total = 0
    cur_s, cur_e = valid[0]
    for s, e in valid[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            total += cur_e - cur_s
            cur_s, cur_e = s, e
    total += cur_e - cur_s
    return total


def _compute_wait_ms(events: list[dict[str, Any]], end_ms: int | None) -> int:
    wait_start: int | None = None
    total = 0
    ordered = sorted(events, key=lambda e: int(e.get("seq", 0)))
    for ev in ordered:
        payload = ev.get("payload") or {}
        state = payload.get("state")
        ts = _parse_ts_ms(ev.get("created") or payload.get("at"))
        if ts is None or state is None:
            continue
        if state in WAITING_STATES:
            if wait_start is None:
                wait_start = ts
        elif wait_start is not None:
            if ts > wait_start:
                total += ts - wait_start
            wait_start = None
    if wait_start is not None and end_ms is not None and end_ms > wait_start:
        total += end_ms - wait_start
    return total


def _trace_id(traceparent: str) -> str:
    parts = (traceparent or "").split("-")
    return parts[1] if len(parts) >= 2 and parts[1] else ""


def _failure_category(detail: dict[str, Any], state: str) -> str:
    if detail.get("failure_category"):
        return str(detail["failure_category"])
    if detail.get("error"):
        err = str(detail["error"])
        if err in ("rate_limit", "timeout", "unavailable", "runtime"):
            return err
        return "runtime"
    gap = str(detail.get("gap") or "")
    if not gap and state not in ("failed", "interrupted"):
        return ""
    if "预算" in gap or "费用" in gap or "时间已耗尽" in gap:
        return "budget"
    if "权限" in gap or "撤销" in gap or "禁止" in gap or "越权" in gap:
        return "permission"
    if "超时" in gap:
        return "timeout"
    if "限流" in gap:
        return "rate_limit"
    if "凭据" in gap or "停用" in gap:
        return "credential"
    if "资料" in gap or "缺少" in gap or "在途" in gap:
        return "data_missing"
    return "execution_gap" if gap else "runtime"


def build_task_trace(
    task: dict[str, Any],
    runs: list[dict[str, Any]],
    events: list[dict[str, Any]],
    usage: dict[str, Any],
    actions: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
    role: str = "maintainer",
) -> dict[str, Any]:
    """Assemble a sanitized, deterministic Trace correlating task, runs, tools, approvals, and cost."""
    spec = task.get("spec") or {}
    binding = spec.get("binding") or {}
    engine = binding.get("engine") or task.get("engine") or "rules"
    traceparent = str(spec.get("traceparent") or "")

    intervals: list[tuple[int, int]] = []
    evidence_refs: list[str] = []
    run_items: list[dict[str, Any]] = []
    all_ts: list[int] = []

    task_created_ms = _parse_ts_ms(task.get("created"))
    if task_created_ms is not None:
        all_ts.append(task_created_ms)

    for ev in events:
        ts = _parse_ts_ms(ev.get("created") or (ev.get("payload") or {}).get("at"))
        if ts is not None:
            all_ts.append(ts)

    for run in runs:
        detail = run.get("detail") or {}
        s_ms = _parse_ts_ms(detail.get("started_at") or run.get("started"))
        e_ms = _parse_ts_ms(detail.get("ended_at"))
        active_ms = detail.get("active_ms")
        if s_ms is not None:
            all_ts.append(s_ms)
        if e_ms is not None:
            all_ts.append(e_ms)
        if s_ms is not None and e_ms is not None and e_ms > s_ms:
            intervals.append((s_ms, e_ms))
            if active_ms is None:
                active_ms = e_ms - s_ms
        elif s_ms is not None and isinstance(active_ms, (int, float)) and active_ms > 0:
            intervals.append((s_ms, s_ms + int(active_ms)))
            all_ts.append(s_ms + int(active_ms))

        refs: list[str] = []
        if detail.get("tool"):
            refs.append(f"tool:{detail['tool']}")
        if detail.get("skill"):
            refs.append(f"skill:{detail['skill']}@{detail.get('version', '1')}")
        if isinstance(detail.get("evidence_refs"), list):
            refs.extend(str(x) for x in detail["evidence_refs"])
        for ref in refs:
            if ref not in evidence_refs:
                evidence_refs.append(ref)

        run_items.append({
            "run_id": run.get("run_id"),
            "parent_id": run.get("parent_id"),
            "resume_of": run.get("resume_of"),
            "role": run.get("role"),
            "state": run.get("state"),
            "tool": detail.get("tool"),
            "skill": detail.get("skill"),
            "rows": detail.get("rows"),
            "started_at": detail.get("started_at") or (
                run.get("started").astimezone(timezone.utc).isoformat()
                if isinstance(run.get("started"), datetime) else run.get("started")
            ),
            "ended_at": detail.get("ended_at"),
            "active_ms": int(active_ms) if isinstance(active_ms, (int, float)) else None,
            "evidence_refs": refs,
            "failure_category": _failure_category(detail, str(run.get("state") or "")),
            "gap": detail.get("gap", ""),
        })

    wall_ms = (max(all_ts) - min(all_ts)) if len(all_ts) >= 2 else 0
    wait_ms = _compute_wait_ms(events, max(all_ts) if all_ts else None)
    active_total_ms = merge_active_ms(intervals)
    # Wait and active never exceed total wall time if timestamps exist.
    if wall_ms and active_total_ms > wall_ms:
        active_total_ms = wall_ms
    if wall_ms and wait_ms > wall_ms:
        wait_ms = wall_ms

    attempts_raw = usage.get("attempts") or []
    attempts: list[dict[str, Any]] = []
    known_costs: list[int] = []
    unknown_cost_count = 0
    known_tokens: list[int] = []
    unknown_token_count = 0

    for item in attempts_raw:
        cost = item.get("cost_micro")
        price_ver = item.get("price_version")
        in_tok = item.get("input")
        out_tok = item.get("output")
        tok_total = (in_tok + out_tok) if isinstance(in_tok, int) and isinstance(out_tok, int) else None
        if isinstance(cost, int) and cost >= 0 and price_ver:
            known_costs.append(cost)
        else:
            cost = None
            unknown_cost_count += 1
        if tok_total is not None:
            known_tokens.append(tok_total)
        else:
            unknown_token_count += 1
        attempts.append({
            "attempt": item.get("attempt"),
            "run_id": item.get("run_id"),
            "role": item.get("role"),
            "engine": item.get("engine") or engine,
            "requested": item.get("requested"),
            "actual": item.get("actual"),
            "version": item.get("version"),
            "switch": item.get("switch", ""),
            "error": item.get("error", ""),
            "failure_category": _failure_category(item, "failed" if item.get("error") else "completed"),
            "ms": item.get("ms"),
            "input_tokens": in_tok if isinstance(in_tok, int) else None,
            "output_tokens": out_tok if isinstance(out_tok, int) else None,
            "price_version": price_ver,
            "cost_micro": cost,
        })

    if not attempts_raw:
        # Pure rule-mode execution has 0 model invocations (known no LLM cost).
        model_calls = int(usage.get("models") or 0)
        if model_calls == 0:
            cost_summary = {
                "status": "known",
                "total_cost_micro": 0,
                "unknown_count": 0,
                "total_tokens": 0,
                "note": "未调用付费模型",
            }
        else:
            cost_summary = {
                "status": "unknown",
                "total_cost_micro": None,
                "unknown_count": model_calls,
                "total_tokens": None,
                "note": "缺少尝试计价明细，不可按 0 估算",
            }
    elif unknown_cost_count > 0:
        cost_summary = {
            "status": "unknown",
            "total_cost_micro": None,
            "unknown_count": unknown_cost_count,
            "total_tokens": sum(known_tokens) if unknown_token_count == 0 else None,
            "note": "存在缺价格或用量未知的尝试，不可按 0 估算",
        }
    else:
        cost_summary = {
            "status": "known",
            "total_cost_micro": sum(known_costs),
            "unknown_count": 0,
            "total_tokens": sum(known_tokens) if unknown_token_count == 0 else None,
            "note": "已按价格版本核算",
        }

    approvals_and_recovery: list[dict[str, Any]] = []
    for act in actions:
        receipt = act.get("receipt") or {}
        approvals_and_recovery.append({
            "kind": "action_receipt",
            "action_key": act.get("action_key"),
            "spent": act.get("spent", 0),
            "status": receipt.get("status") or receipt.get("state") or "recorded",
            "plan": receipt.get("plan"),
            "version": receipt.get("version"),
        })
    for r in run_items:
        if r["resume_of"]:
            approvals_and_recovery.append({
                "kind": "recovery",
                "run_id": r["run_id"],
                "resume_of": r["resume_of"],
                "role": r["role"],
                "state": r["state"],
            })

    trace = {
        "task_id": task.get("task_id"),
        "store_id": task.get("store_id"),
        "state": task.get("state"),
        "retry_of": task.get("retry_of"),
        "engine": engine,
        "binding_version": binding.get("version", 0),
        "trace_id": _trace_id(traceparent),
        "traceparent": traceparent if role in ("maintainer", "admin", "publisher") else "",
        "timing": {
            "wall_ms": wall_ms,
            "active_ms": active_total_ms,
            "wait_ms": wait_ms,
        },
        "cost": cost_summary,
        "runs": run_items,
        "attempts": attempts if role in ("maintainer", "admin", "publisher") else [
            {k: a[k] for k in ("attempt", "role", "engine", "requested", "actual", "switch", "error", "failure_category")}
            for a in attempts
        ],
        "approvals_and_recovery": approvals_and_recovery,
        "evidence_refs": evidence_refs,
        "export_enabled": False,
    }
    return sanitize_trace(trace)


def load_task_trace(db, task: dict[str, Any], user) -> dict[str, Any]:
    """Read runs, events, budget usage, and action receipts from Full PostgreSQL."""
    from app.services.runtime import models

    runs = db.execute(
        """SELECT run_id, parent_id, resume_of, role, state, detail, started
           FROM runs WHERE space=%s AND store_id=%s AND task_id=%s ORDER BY started""",
        full.key(task),
    ).fetchall()
    events = db.execute(
        """SELECT seq, kind, payload, created
           FROM events WHERE space=%s AND store_id=%s AND task_id=%s ORDER BY seq""",
        full.key(task),
    ).fetchall()
    actions = db.execute(
        """SELECT action_key, receipt, spent
           FROM plan_actions WHERE space=%s AND store_id=%s AND task_id=%s ORDER BY action_key""",
        full.key(task),
    ).fetchall()
    usage = models.ledger(db, task)
    from app.config import get_settings

    trace = build_task_trace(task, runs, events, usage, actions, role=user.role)
    trace["export_enabled"] = bool(get_settings().observability_export_enabled)
    return trace
