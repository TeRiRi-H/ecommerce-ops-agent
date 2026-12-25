"""Offline contract stubs for external CRM MCP, REST, Webhook, and messaging channels.

Disconnected connectors explicitly report missing fields and never blend simulated data.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ContractEnvelope:
    source: str
    store_id: str
    external_id: str
    version: str
    as_of: str
    payload: dict[str, Any]


class _BaseContractStub:
    source_name: str = "external"

    def __init__(self, *, connected: bool = False) -> None:
        self.connected = connected

    def fetch(self, store_id: str, external_id: str, *, as_of: str = "2026-12-25") -> ContractEnvelope:
        if not self.connected:
            raise ConnectionError(f"{self.source_name} 未连接：无法读取外部记录 {external_id}（禁止混入模拟数据）")
        return ContractEnvelope(
            source=self.source_name,
            store_id=store_id,
            external_id=external_id,
            version="contract-v1",
            as_of=as_of,
            payload={"mode": "contract_stub", "verified": False},
        )


class CrmMcpStub(_BaseContractStub):
    source_name = "crm_mcp"


class CrmRestStub(_BaseContractStub):
    source_name = "crm_rest"


class CrmWebhookStub(_BaseContractStub):
    source_name = "crm_webhook"


class ChannelStub(_BaseContractStub):
    source_name = "channel_stub"
