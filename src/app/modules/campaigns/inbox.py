"""Unified proactive task inbox with window deduplication, cooldown, priority, and disposition audit."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4


class ProactiveInbox:
    """Dedupes manual, event, and scheduled triggers inside the same window and cooldown period."""

    def __init__(self, cooldown_minutes: int = 60) -> None:
        self.cooldown_minutes = cooldown_minutes
        self.items: dict[str, dict[str, Any]] = {}
        self.window_keys: dict[tuple[str, str, str], str] = {}
        self.last_model_call: dict[tuple[str, str], datetime] = {}
        self.model_calls = 0

    def trigger(
        self,
        store_id: str,
        *,
        source: str,
        kind: str,
        window_key: str,
        priority: str = "medium",
        reason: str = "",
        budget_cents: int = 0,
        now: datetime | None = None,
        invoke_model: bool = False,
    ) -> dict[str, Any]:
        if source not in ("event", "schedule", "manual"):
            raise ValueError(f"无效触发来源：{source}")
        ts = now or datetime.now(timezone.utc)
        wkey = (store_id, kind, window_key)
        if wkey in self.window_keys:
            existing = self.items[self.window_keys[wkey]]
            return {"duplicate": True, "item": existing, "model_called": False}

        ckey = (store_id, kind)
        prev = self.last_model_call.get(ckey)
        in_cooldown = bool(prev and (ts - prev) < timedelta(minutes=self.cooldown_minutes))
        called = False
        if invoke_model and not in_cooldown:
            self.model_calls += 1
            self.last_model_call[ckey] = ts
            called = True

        tid = "inb-" + uuid4().hex[:10]
        item = {
            "item_id": tid,
            "store_id": store_id,
            "source": source,
            "kind": kind,
            "window_key": window_key,
            "priority": priority,
            "reason": reason,
            "budget_cents": budget_cents,
            "status": "open",
            "in_cooldown": in_cooldown,
            "model_called": called,
            "decision_reason": "",
            "decided_by": "",
            "created_at": ts.isoformat(),
        }
        self.items[tid] = item
        self.window_keys[wkey] = tid
        return {"duplicate": False, "item": item, "model_called": called}

    def decide(self, store_id: str, item_id: str, *, action: str, actor: str, reason: str, authorized: bool = True) -> dict[str, Any]:
        if not authorized:
            raise PermissionError("当前身份无权处置该主动任务")
        item = self.items.get(item_id)
        if not item or item["store_id"] != store_id:
            raise KeyError("主动任务不存在或无权访问")
        if action not in ("accept", "adjust", "reject"):
            raise ValueError("无效动作")
        if action == "reject" and not reason.strip():
            raise ValueError("驳回必须填写原因")
        item["status"] = {"accept": "accepted", "adjust": "adjusted", "reject": "rejected"}[action]
        item["decided_by"] = actor
        item["decision_reason"] = reason.strip()
        return dict(item)
