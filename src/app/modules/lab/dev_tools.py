"""Restricted developer tools: Playground allowlist, MCP Inspector, event browser, logical topology."""
from __future__ import annotations

from typing import Any

REGISTERED_MCP_TOOLS = frozenset({
    "erp.get_supplier_terms",
    "erp.get_in_transit",
    "erp.health_check",
})

LOGICAL_TOPOLOGY = (
    {"service": "frontend", "role": "Web UI (3 perspectives)", "status": "ok"},
    {"service": "fastapi", "role": "API & Auth Gateway", "status": "ok"},
    {"service": "pi-runtime", "role": "Read-only Tool Loop", "status": "isolated"},
    {"service": "worker", "role": "Task & Approval Recovery", "status": "ok"},
    {"service": "erp-mcp", "role": "Read-only ERP Sandbox", "status": "ok"},
    {"service": "postgresql", "role": "Authoritative Store (Full)", "status": "optional"},
    {"service": "redis", "role": "Wakeup / Cache / Rate Limit", "status": "optional"},
    {"service": "rabbitmq", "role": "Domain Events Topic", "status": "optional"},
    {"service": "minio", "role": "Private Knowledge Objects", "status": "optional"},
)


def inspect_mcp_tool(tool_name: str, *, target_url: str | None = None) -> dict[str, Any]:
    if target_url:
        raise PermissionError("禁止连接任意外部地址")
    if tool_name not in REGISTERED_MCP_TOOLS:
        raise PermissionError(f"未登记工具：{tool_name}")
    return {"tool": tool_name, "mode": "read_only_sandbox", "allowed": True, "schema_version": "1.0"}


def logical_topology() -> list[dict[str, str]]:
    """Return logical service names only — never credentials, internal IPs, or DSNs."""
    return [dict(item) for item in LOGICAL_TOPOLOGY]
