"""Isolated fault laboratory partitioned by lab_space so resets never affect sibling spaces."""
from __future__ import annotations

from typing import Any
from uuid import uuid4


class FaultLab:
    """Per-space fault injection & DLQ sandbox; public visitors are blocked at the API boundary."""

    def __init__(self) -> None:
        self.spaces: dict[str, dict[str, Any]] = {}

    def _space(self, lab_space: str) -> dict[str, Any]:
        return self.spaces.setdefault(lab_space, {
            "events": [],
            "dlq": [],
            "backlog": 0,
            "tool_down": False,
            "retries": 0,
        })

    def inject_event(self, lab_space: str, *, trace_id: str, event_type: str, fail: bool = False) -> dict[str, Any]:
        st = self._space(lab_space)
        eid = "lab-" + uuid4().hex[:8]
        rec = {"event_id": eid, "trace_id": trace_id, "event_type": event_type, "state": "dead" if fail else "delivered"}
        st["events"].append(rec)
        if fail:
            st["dlq"].append(rec)
            st["backlog"] += 1
        return rec

    def replay_dlq(self, lab_space: str, event_id: str) -> dict[str, Any]:
        st = self._space(lab_space)
        item = next((x for x in st["dlq"] if x["event_id"] == event_id), None)
        if not item:
            raise KeyError("死信事件不存在")
        item["state"] = "delivered"
        st["dlq"] = [x for x in st["dlq"] if x["event_id"] != event_id]
        st["backlog"] = max(0, st["backlog"] - 1)
        st["retries"] += 1
        return item

    def set_tool_down(self, lab_space: str, down: bool) -> dict[str, Any]:
        st = self._space(lab_space)
        st["tool_down"] = bool(down)
        return {"lab_space": lab_space, "tool_down": st["tool_down"]}

    def snapshot(self, lab_space: str) -> dict[str, Any]:
        st = self._space(lab_space)
        return {"lab_space": lab_space, "events": list(st["events"]), "dlq": list(st["dlq"]),
                "backlog": st["backlog"], "tool_down": st["tool_down"], "retries": st["retries"]}

    def reset(self, lab_space: str) -> dict[str, Any]:
        self.spaces[lab_space] = {"events": [], "dlq": [], "backlog": 0, "tool_down": False, "retries": 0}
        return self.snapshot(lab_space)
