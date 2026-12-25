"""Eight target Agent roles, legacy compatibility aliases, and versioned A2A message validation."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

REGISTRY_VERSION = "2.0"

ROLES: dict[str, dict[str, Any]] = {
    "supervisor": {"version": "2.0", "tools": ["delegate", "daily", "sales", "channels", "members", "diagnose", "products", "inventory"], "write": False, "can_approve": False},
    "sales_analyst": {"version": "2.0", "tools": ["sales", "channels", "members", "diagnose"], "write": False, "can_approve": False},
    "inventory": {"version": "2.0", "tools": ["inventory", "products"], "write": False, "can_approve": False},
    "procurement": {"version": "2.0", "tools": ["supply", "quote"], "write": False, "can_approve": False},
    "customer_insight": {"version": "2.0", "tools": ["crm_segments", "crm_rfm"], "write": False, "can_approve": False},
    "marketing": {"version": "2.0", "tools": ["campaign_draft", "margin_check"], "write": False, "can_approve": False},
    "content": {"version": "2.0", "tools": ["copy_draft"], "write": False, "can_approve": False},
    "review": {"version": "2.0", "tools": ["evidence_audit"], "write": False, "can_approve": False},
}

LEGACY_ALIASES = {
    "analytics": "sales_analyst",
    "product": "inventory",
}


def resolve_role(name: str) -> str:
    canonical = LEGACY_ALIASES.get(name, name)
    if canonical not in ROLES:
        raise ValueError(f"未注册角色：{name}")
    return canonical


def list_registry(*, model_overrides: dict[str, str] | None = None) -> list[dict[str, Any]]:
    overrides = model_overrides or {}
    return [
        {
            "role": role,
            "version": spec["version"],
            "tools": list(spec["tools"]),
            "model": overrides.get(role, "default"),
            "external_delegation": False,
            "can_approve": False,
            "a2a_endpoint": f"internal://a2a/{role}",
        }
        for role, spec in ROLES.items()
    ]


@dataclass(frozen=True)
class A2AMessage:
    task_id: str
    parent_run_id: str
    sender_role: str
    target_role: str
    capability: str
    schema_version: str
    budget_remaining: int
    evidence_refs: tuple[str, ...]
    payload: dict[str, Any]


def validate_message(msg: A2AMessage) -> dict[str, Any]:
    if msg.schema_version != REGISTRY_VERSION:
        raise ValueError(f"A2A 消息版本过期：{msg.schema_version} != {REGISTRY_VERSION}")
    sender = resolve_role(msg.sender_role)
    target = resolve_role(msg.target_role)
    spec = ROLES[target]
    if msg.capability not in spec["tools"]:
        raise PermissionError(f"角色 {target} 未声明能力 {msg.capability}")
    if msg.budget_remaining < 0:
        raise ValueError("剩余预算不足")
    return {
        "accepted": True,
        "sender": sender,
        "target": target,
        "capability": msg.capability,
        "schema_version": msg.schema_version,
    }


def route_query(topics: list[str]) -> list[str]:
    """Simple single-topic questions skip delegation completely."""
    if len(topics) <= 1:
        return []
    mapping = {
        "sales": "sales_analyst",
        "channels": "sales_analyst",
        "members": "sales_analyst",
        "diagnose": "sales_analyst",
        "products": "inventory",
        "inventory": "inventory",
        "supply": "procurement",
        "crm": "customer_insight",
        "campaign": "marketing",
        "copy": "content",
    }
    selected: list[str] = []
    for t in topics:
        role = mapping.get(t)
        if role and role not in selected:
            selected.append(role)
    return selected
