"""Version-locked workflow registry, DAG executor with approval resume, and dry-run isolation."""
from __future__ import annotations

from typing import Any, Callable
from uuid import uuid4

from app.modules.workflows.compiler import compile_workflow


class WorkflowStore:
    """In-memory versioned workflow definitions & locked execution instances."""

    def __init__(self) -> None:
        self.definitions: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.runs: dict[str, dict[str, Any]] = {}
        self.action_receipts: set[tuple[str, str]] = set()
        self.reports: list[dict[str, Any]] = []
        self.schedules: list[dict[str, Any]] = []

    def publish(self, store_id: str, workflow_id: str, raw: str | dict[str, Any]) -> dict[str, Any]:
        compiled = compile_workflow(raw)
        history = self.definitions.setdefault((store_id, workflow_id), [])
        version = len(history) + 1
        entry = {"workflow_id": workflow_id, "store_id": store_id, "version": version, "compiled": compiled, "active": True}
        for h in history:
            h["active"] = False
        history.append(entry)
        return entry

    def active(self, store_id: str, workflow_id: str) -> dict[str, Any]:
        history = self.definitions.get((store_id, workflow_id), [])
        for h in reversed(history):
            if h["active"]:
                return h
        raise KeyError("工作流未发布")

    def rollback(self, store_id: str, workflow_id: str) -> dict[str, Any]:
        history = self.definitions.get((store_id, workflow_id), [])
        if len(history) < 2:
            raise ValueError("没有可回滚的上一版本")
        prev = history[-2]
        for h in history:
            h["active"] = False
        prev["active"] = True
        return prev

    def start_run(
        self,
        store_id: str,
        workflow_id: str,
        *,
        window_key: str = "default",
        context: dict[str, Any] | None = None,
        dry_run: bool = False,
        handlers: dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]] | None = None,
        compiled_override: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if compiled_override is not None:
            version = 0
            compiled = compiled_override
        else:
            defn = self.active(store_id, workflow_id)
            version = defn["version"]
            compiled = defn["compiled"]

        run_id = "wfr-" + uuid4().hex[:10]
        run: dict[str, Any] = {
            "run_id": run_id,
            "store_id": store_id,
            "workflow_id": workflow_id,
            "workflow_version": version,
            "digest": compiled["digest"],
            "window_key": window_key,
            "dry_run": dry_run,
            "state": "running",
            "context": dict(context or {}),
            "node_states": {},
            "node_metrics": {},
            "compiled": compiled,
            "waiting_node": None,
            "loop_count": 1,
        }
        self.runs[run_id] = run
        self._advance(run, handlers or {})
        return self._public(run)

    def decide_approval(
        self,
        run_id: str,
        *,
        approved: bool,
        approver: str,
        handlers: dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]] | None = None,
    ) -> dict[str, Any]:
        run = self.runs.get(run_id)
        if not run:
            raise KeyError("运行实例不存在")
        if run["state"] != "waiting_approval":
            raise ValueError(f"当前状态 {run['state']} 不可审批")
        node_id = run["waiting_node"]
        if not approved:
            run["node_states"][node_id] = "rejected"
            run["state"] = "rejected"
            run["waiting_node"] = None
            return self._public(run)

        run["node_states"][node_id] = "completed"
        run["context"]["approved_by"] = approver
        run["waiting_node"] = None
        run["state"] = "running"
        # Locked to run["compiled"] — never reads newer template versions!
        self._advance(run, handlers or {})
        return self._public(run)

    def _advance(
        self,
        run: dict[str, Any],
        handlers: dict[str, Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]],
    ) -> None:
        compiled = run["compiled"]
        for node in compiled["nodes"]:
            nid = node["id"]
            if nid in run["node_states"]:
                continue
            deps = node["depends_on"]
            dep_states = [run["node_states"].get(d) for d in deps]
            if deps:
                if node["join"] == "all" and any(s == "skipped" for s in dep_states):
                    run["node_states"][nid] = "skipped"
                    continue
                if node["join"] == "any" and all(s == "skipped" for s in dep_states):
                    run["node_states"][nid] = "skipped"
                    continue
            cond = node.get("condition")
            if cond and not run["context"].get(cond):
                run["node_states"][nid] = "skipped"
                continue
            if node["type"] == "approval":
                run["node_states"][nid] = "waiting_approval"
                run["state"] = "waiting_approval"
                run["waiting_node"] = nid
                return
            if node["type"] == "file" and not run["dry_run"]:
                # Idempotent report persistence keyed by (run_id, node_id) / window_key.
                receipt_key = (f"{run['store_id']}:{run['workflow_id']}:{run['window_key']}", nid)
                if receipt_key not in self.action_receipts:
                    self.action_receipts.add(receipt_key)
                    self.reports.append({
                        "store_id": run["store_id"],
                        "workflow_id": run["workflow_id"],
                        "window_key": run["window_key"],
                        "version": run["workflow_version"],
                        "node_id": nid,
                    })
            if nid in handlers:
                out = handlers[nid](node, run["context"])
                run["context"].update(out or {})
            run["node_states"][nid] = "completed"
            run["node_metrics"][nid] = {"ms": 1, "tokens": 0}
        run["state"] = "completed"

    @staticmethod
    def _public(run: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in run.items() if k != "compiled"}
