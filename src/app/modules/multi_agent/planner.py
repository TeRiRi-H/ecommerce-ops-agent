"""Structured DAG plan executor with versioned Blackboard, Reviewer node, and atomic quota."""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from typing import Any, Callable


def digest_input(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


class SharedBudget:
    """Thread-safe shared task budget so racing workers win the final slot at most once."""

    def __init__(self, max_calls: int = 10, max_replans: int = 2) -> None:
        self._lock = threading.Lock()
        self.max_calls = max_calls
        self.used_calls = 0
        self.max_replans = max_replans
        self.used_replans = 0

    def reserve(self, count: int = 1) -> bool:
        with self._lock:
            if self.used_calls + count > self.max_calls:
                return False
            self.used_calls += count
            return True

    def consume_replan(self) -> bool:
        with self._lock:
            if self.used_replans >= self.max_replans:
                return False
            self.used_replans += 1
            return True


class Blackboard:
    """Version-fenced structured evidence store keyed by (task_id, node_id, input_digest, plan_version)."""

    def __init__(self, task_id: str, plan_version: int = 1) -> None:
        self._lock = threading.Lock()
        self.task_id = task_id
        self.plan_version = plan_version
        self._entries: dict[str, dict[str, Any]] = {}

    def write(self, node_id: str, input_digest: str, plan_version: int, evidence: dict[str, Any]) -> None:
        with self._lock:
            if plan_version < self.plan_version:
                raise ValueError(f"过期分支写入被拒绝：{node_id} v{plan_version} < v{self.plan_version}")
            self._entries[node_id] = {
                "node_id": node_id,
                "input_digest": input_digest,
                "plan_version": plan_version,
                "evidence": evidence,
            }

    def read(self, node_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._entries.get(node_id)

    def invalidate_dependents(self, node_ids: list[str]) -> None:
        with self._lock:
            self.plan_version += 1
            for nid in node_ids:
                self._entries.pop(nid, None)


@dataclass
class PlanNode:
    node_id: str
    role: str
    depends_on: tuple[str, ...] = ()
    inputs: dict[str, Any] = field(default_factory=dict)


class ExecutionPlan:
    """Runs DAG nodes reusing intact Blackboard evidence during bounded replans."""

    def __init__(
        self,
        task_id: str,
        nodes: list[PlanNode],
        *,
        budget: SharedBudget | None = None,
    ) -> None:
        self.task_id = task_id
        self.nodes = nodes
        self.budget = budget or SharedBudget()
        self.board = Blackboard(task_id, plan_version=1)
        self.call_counts: dict[str, int] = {}

    def run(self, executors: dict[str, Callable[[PlanNode, Blackboard], dict[str, Any]]]) -> dict[str, Any]:
        statuses: dict[str, str] = {}
        paused: list[str] = []
        rejected: list[str] = []
        for node in self.nodes:
            in_dig = digest_input(node.inputs)
            cached = self.board.read(node.node_id)
            if cached and cached["input_digest"] == in_dig:
                statuses[node.node_id] = "reused"
                continue
            if any(statuses.get(dep) in ("paused", "failed", "rejected") for dep in node.depends_on):
                statuses[node.node_id] = "paused"
                paused.append(node.node_id)
                continue
            if not self.budget.reserve(1):
                statuses[node.node_id] = "budget_exhausted"
                paused.append(node.node_id)
                continue
            self.call_counts[node.node_id] = self.call_counts.get(node.node_id, 0) + 1
            result = executors[node.node_id](node, self.board)
            status = result.get("status", "completed")
            statuses[node.node_id] = status
            if status == "paused":
                paused.append(node.node_id)
                continue
            if status == "rejected":
                rejected.append(node.node_id)
                # Reviewer can reject with recommendations, never self-approve.
                self.board.write(node.node_id, in_dig, self.board.plan_version, {**result, "approved": False})
                continue
            self.board.write(node.node_id, in_dig, self.board.plan_version, result)

        return {
            "task_id": self.task_id,
            "plan_version": self.board.plan_version,
            "statuses": statuses,
            "paused": paused,
            "rejected": rejected,
            "call_counts": dict(self.call_counts),
            "budget_used": self.budget.used_calls,
            "draft_only": True,
            "coupon_receipts": 0,
        }

    def replan_with_updated_inputs(self, node_id: str, new_inputs: dict[str, Any], dependents: list[str]) -> bool:
        if not self.budget.consume_replan():
            return False
        for n in self.nodes:
            if n.node_id == node_id:
                n.inputs = dict(new_inputs)
        self.board.invalidate_dependents([node_id, *dependents])
        return True
