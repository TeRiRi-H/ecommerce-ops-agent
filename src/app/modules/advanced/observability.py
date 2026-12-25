"""Optional off-by-default Prometheus, Loki, and Langfuse redacted adapters."""
from __future__ import annotations

from typing import Any

from app.services.evaluation.export import MemoryExportLedger, deliver_events
from app.services.evaluation.trace import sanitize_trace


class AdvancedObservability:
    """All adapters default to disabled and never alter business counts or cost on outage."""

    def __init__(self, *, prometheus: bool = False, loki: bool = False, langfuse: bool = False) -> None:
        self.prometheus_enabled = prometheus
        self.loki_enabled = loki
        self.langfuse_enabled = langfuse
        self.counters: dict[str, int] = {"tasks_total": 0, "dlq_total": 0, "model_cost_micro": 0}
        self.logs: list[dict[str, Any]] = []
        self.langfuse_ledger = MemoryExportLedger()

    def render_prometheus(self) -> str:
        lines = [
            "# HELP xingfan_tasks_total Total tasks processed",
            "# TYPE xingfan_tasks_total counter",
            f"xingfan_tasks_total {self.counters['tasks_total']}",
            "# HELP xingfan_dlq_total Total dead-letter events",
            "# TYPE xingfan_dlq_total counter",
            f"xingfan_dlq_total {self.counters['dlq_total']}",
            "# HELP xingfan_model_cost_micro Total known model cost in micro-currency",
            "# TYPE xingfan_model_cost_micro counter",
            f"xingfan_model_cost_micro {self.counters['model_cost_micro']}",
        ]
        return "\n".join(lines) + "\n"

    def emit_loki(self, record: dict[str, Any]) -> bool:
        if not self.loki_enabled:
            return False
        self.logs.append(sanitize_trace(record))
        return True

    def export_langfuse(self, events: list[dict[str, Any]], *, sender=None) -> dict[str, Any]:
        return deliver_events(
            self.langfuse_ledger,
            events,
            "langfuse",
            enabled=self.langfuse_enabled,
            sender=sender,
        )
