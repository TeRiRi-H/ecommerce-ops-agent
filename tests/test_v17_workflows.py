"""v1.7 tests covering V47: YAML/JSON equivalence, cycle/depth/tool checks, locked-version resume, and rollback."""
from __future__ import annotations

import copy
import json

import pytest
import yaml

from app.modules.workflows.compiler import WorkflowCompileError, compile_workflow
from app.modules.workflows.engine import WorkflowStore
from app.modules.workflows.templates import DAILY_REPORT_TEMPLATE


def test_v47_yaml_json_digest_equivalence_and_layout_ignored():
    j = compile_workflow(json.dumps(DAILY_REPORT_TEMPLATE, ensure_ascii=False))
    y = compile_workflow(yaml.safe_dump(DAILY_REPORT_TEMPLATE, allow_unicode=True))
    assert j["digest"] == y["digest"]

    moved = copy.deepcopy(DAILY_REPORT_TEMPLATE)
    moved["nodes"][0]["config"] = {"layout": {"x": 500, "y": 240}}
    assert compile_workflow(moved)["digest"] == j["digest"]


def test_v47_rejects_cycle_unknown_node_depth_and_unauthorized_tool():
    cycle = {"name": "c", "nodes": [
        {"id": "a", "type": "transform", "depends_on": ["b"]},
        {"id": "b", "type": "transform", "depends_on": ["a"]},
    ]}
    with pytest.raises(WorkflowCompileError, match="循环依赖"):
        compile_workflow(cycle)

    unknown = {"name": "u", "nodes": [{"id": "a", "type": "transform", "depends_on": ["missing"]}]}
    with pytest.raises(WorkflowCompileError, match="未知节点"):
        compile_workflow(unknown)

    bad_tool = {"name": "t", "nodes": [{"id": "a", "type": "tool", "tool": "exec_shell"}]}
    with pytest.raises(WorkflowCompileError, match="未授权工具"):
        compile_workflow(bad_tool)

    bad_var = {"name": "v", "nodes": [{"id": "a", "type": "transform", "inputs": ["ghost"]}]}
    with pytest.raises(WorkflowCompileError, match="未声明变量"):
        compile_workflow(bad_var)

    deep: dict = {"leaf": 1}
    for _ in range(12):
        deep = {"nested": deep}
    with pytest.raises(WorkflowCompileError, match="嵌套深度"):
        compile_workflow({"name": "d", "nodes": [{"id": "a", "type": "transform", "config": deep}]})


def test_v47_approval_version_lock_idempotent_file_and_rollback():
    store = WorkflowStore()
    v1 = store.publish("store_001", "daily_report_v1", DAILY_REPORT_TEMPLATE)

    # Dry run never creates schedules or persists reports.
    dry = store.start_run("store_001", "daily_report_v1", window_key="2026-12-24", dry_run=True)
    assert dry["state"] == "waiting_approval"
    store.decide_approval(dry["run_id"], approved=True, approver="reviewer")
    assert len(store.reports) == 0 and len(store.schedules) == 0

    # Real run pauses for approval; publish v2 mid-flight; v1 instance MUST keep v1 digest.
    r1 = store.start_run("store_001", "daily_report_v1", window_key="2026-12-25", dry_run=False)
    v2_def = copy.deepcopy(DAILY_REPORT_TEMPLATE)
    v2_def["nodes"][1]["label"] = "引用最新制度 v2"
    v2 = store.publish("store_001", "daily_report_v1", v2_def)
    assert v2["version"] == 2 and v2["compiled"]["digest"] != v1["compiled"]["digest"]

    resumed = store.decide_approval(r1["run_id"], approved=True, approver="reviewer")
    assert resumed["state"] == "completed"
    assert resumed["workflow_version"] == 1
    assert resumed["digest"] == v1["compiled"]["digest"]
    assert len(store.reports) == 1

    # Duplicate trigger for same window_key writes NO second report.
    r_dup = store.start_run("store_001", "daily_report_v1", window_key="2026-12-25", dry_run=False)
    store.decide_approval(r_dup["run_id"], approved=True, approver="reviewer")
    assert len(store.reports) == 1

    # Rollback reverts new instances to v1.
    rb = store.rollback("store_001", "daily_report_v1")
    assert rb["version"] == 1
