"""Safe YAML/JSON workflow compiler producing identical canonical AST and SHA256 digest."""
from __future__ import annotations

import hashlib
import json
from collections import deque
from typing import Any

import yaml

NODE_TYPES = frozenset({
    "trigger", "agent", "tool", "knowledge", "condition", "parallel",
    "join", "transform", "approval", "input", "file", "command", "notify",
})
ALLOWED_TOOLS = frozenset({
    "sales", "channels", "members", "diagnose", "products", "inventory",
    "daily", "supply", "quote", "crm_segments", "crm_rfm",
    "knowledge_search", "campaign_draft", "report_write", "todo_create",
})
MAX_BYTES = 65_536
MAX_DEPTH = 10
MAX_NODES = 30


class WorkflowCompileError(ValueError):
    """Raised before execution when a workflow definition fails validation."""


def _check_depth(obj: Any, depth: int = 0) -> None:
    if depth > MAX_DEPTH:
        raise WorkflowCompileError(f"输入嵌套深度超过上限 {MAX_DEPTH}")
    if isinstance(obj, dict):
        for v in obj.values():
            _check_depth(v, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            _check_depth(v, depth + 1)


def parse_definition(raw: str | dict[str, Any], *, fmt: str = "auto") -> dict[str, Any]:
    if isinstance(raw, dict):
        doc = raw
    else:
        if len(raw.encode("utf-8")) > MAX_BYTES:
            raise WorkflowCompileError(f"定义体积超过 {MAX_BYTES} 字节上限")
        if fmt == "json" or (fmt == "auto" and raw.lstrip().startswith("{")):
            try:
                doc = json.loads(raw)
            except ValueError as exc:
                raise WorkflowCompileError(f"JSON 解析失败：{exc}") from exc
        else:
            try:
                doc = yaml.safe_load(raw)
            except yaml.YAMLError as exc:
                raise WorkflowCompileError(f"YAML 安全解析失败：{exc}") from exc
    if not isinstance(doc, dict):
        raise WorkflowCompileError("工作流定义必须为对象映射")
    _check_depth(doc)
    return doc


def compile_workflow(
    raw: str | dict[str, Any],
    *,
    fmt: str = "auto",
    authorized_tools: frozenset[str] = ALLOWED_TOOLS,
) -> dict[str, Any]:
    """Validate structure, variable references, tool permissions, and cycles; drop layout metadata from digest."""
    doc = parse_definition(raw, fmt=fmt)
    name = str(doc.get("name") or "").strip()
    if not name:
        raise WorkflowCompileError("缺少工作流名称 name")
    nodes_raw = doc.get("nodes")
    if not isinstance(nodes_raw, list) or not nodes_raw:
        raise WorkflowCompileError("nodes 必须为非空数组")
    if len(nodes_raw) > MAX_NODES:
        raise WorkflowCompileError(f"节点数超过上限 {MAX_NODES}")

    max_loops = int(doc.get("max_loops", 1))
    if max_loops < 1 or max_loops > 5:
        raise WorkflowCompileError("max_loops 须在 1–5 之间")

    declared_vars = set(doc.get("inputs", []))
    nodes: dict[str, dict[str, Any]] = {}
    outputs_by_node: dict[str, set[str]] = {}
    edges: list[tuple[str, str]] = []
    node_errors: dict[str, list[str]] = {}

    for item in nodes_raw:
        if not isinstance(item, dict):
            raise WorkflowCompileError("节点必须为对象")
        nid = str(item.get("id") or "").strip()
        ntype = str(item.get("type") or "").strip()
        if not nid:
            raise WorkflowCompileError("存在缺少 id 的节点")
        if nid in nodes:
            raise WorkflowCompileError(f"重复节点 id：{nid}")
        if ntype not in NODE_TYPES:
            raise WorkflowCompileError(f"未知节点类型：{ntype}（节点 {nid}）")
        if ntype == "tool":
            tool_name = str(item.get("tool") or "")
            if tool_name not in authorized_tools:
                raise WorkflowCompileError(f"节点 {nid} 引用未授权工具：{tool_name}")
        deps = item.get("depends_on", [])
        if not isinstance(deps, list):
            raise WorkflowCompileError(f"节点 {nid} 的 depends_on 必须为数组")
        outputs = set(item.get("outputs", []))
        outputs_by_node[nid] = outputs
        join_mode = item.get("join", "all")
        if join_mode not in ("all", "any"):
            raise WorkflowCompileError(f"节点 {nid} 的汇合策略 join 仅支持 all/any")
        # Strip visual layout metadata so rearranging canvas coordinates never changes semantic digest.
        nodes[nid] = {
            "id": nid,
            "type": ntype,
            "label": str(item.get("label") or nid),
            "tool": item.get("tool"),
            "depends_on": sorted(str(d) for d in deps),
            "inputs": sorted(str(v) for v in item.get("inputs", [])),
            "outputs": sorted(str(v) for v in outputs),
            "condition": item.get("condition"),
            "join": join_mode,
            "config": {k: v for k, v in (item.get("config") or {}).items() if k != "layout"},
        }

    # Check dependency targets, variable availability, and construct DAG.
    indegree: dict[str, int] = {nid: 0 for nid in nodes}
    children: dict[str, list[str]] = {nid: [] for nid in nodes}
    available_vars = set(declared_vars)
    for out_set in outputs_by_node.values():
        available_vars |= out_set

    for nid, node in nodes.items():
        for dep in node["depends_on"]:
            if dep not in nodes:
                raise WorkflowCompileError(f"节点 {nid} 依赖未知节点：{dep}")
            children[dep].append(nid)
            indegree[nid] += 1
            edges.append((dep, nid))
        for var in node["inputs"]:
            if var not in available_vars:
                node_errors.setdefault(nid, []).append(f"引用未声明变量：{var}")
                raise WorkflowCompileError(f"节点 {nid} 引用未声明变量：{var}")

    # Kahn topological sort for cycle detection and canonical execution order.
    q = deque(sorted(nid for nid, deg in indegree.items() if deg == 0))
    order: list[str] = []
    while q:
        cur = q.popleft()
        order.append(cur)
        for nxt in sorted(children[cur]):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                q.append(nxt)
    if len(order) != len(nodes):
        raise WorkflowCompileError("工作流存在循环依赖，禁止发布")

    canonical = {
        "name": name,
        "schema_version": "1.0",
        "inputs": sorted(declared_vars),
        "max_loops": max_loops,
        "nodes": [nodes[nid] for nid in order],
        "edges": sorted(edges),
    }
    digest = hashlib.sha256(
        json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {**canonical, "order": order, "digest": digest, "node_errors": node_errors}
