"""Optional, off-by-default redacted observability export with destination dedupe."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Protocol

from app.services.evaluation.trace import sanitize_trace

EXPORT_ALLOWLIST = (
    "event_id", "trace_id", "task_id", "store_id", "kind", "engine",
    "status", "wall_ms", "active_ms", "wait_ms", "tokens",
    "cost_micro", "cost_status", "failure_category", "evidence_refs", "occurred_at",
)


def serialize_export_event(event: dict[str, Any]) -> dict[str, Any]:
    """Keep strictly whitelisted, redacted fields. Never export prompts, raw rows, or secrets."""
    sanitized = sanitize_trace(event)
    payload: dict[str, Any] = {}
    for field in EXPORT_ALLOWLIST:
        if field in sanitized:
            payload[field] = sanitized[field]
    payload.setdefault("occurred_at", datetime.now(timezone.utc).isoformat())
    if "evidence_refs" in payload and not isinstance(payload["evidence_refs"], list):
        payload["evidence_refs"] = []
    return payload


class Ledger(Protocol):
    def is_delivered(self, destination: str, event_id: str, store_id: str) -> bool: ...
    def mark_delivered(self, destination: str, event_id: str, store_id: str, payload: dict[str, Any]) -> None: ...
    def mark_failed(self, destination: str, event_id: str, store_id: str, payload: dict[str, Any], error: str) -> None: ...


class MemoryExportLedger:
    """In-memory export ledger for isolated unit tests and offline previews."""

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str, str], dict[str, Any]] = {}

    def is_delivered(self, destination: str, event_id: str, store_id: str) -> bool:
        row = self.rows.get((store_id, destination, event_id))
        return bool(row and row["status"] == "delivered")

    def mark_delivered(self, destination: str, event_id: str, store_id: str, payload: dict[str, Any]) -> None:
        key = (store_id, destination, event_id)
        prev = self.rows.get(key, {"attempts": 0})
        self.rows[key] = {
            "store_id": store_id,
            "destination": destination,
            "event_id": event_id,
            "status": "delivered",
            "attempts": prev["attempts"] + 1,
            "payload": payload,
            "last_error": "",
        }

    def mark_failed(self, destination: str, event_id: str, store_id: str, payload: dict[str, Any], error: str) -> None:
        key = (store_id, destination, event_id)
        prev = self.rows.get(key, {"attempts": 0})
        self.rows[key] = {
            "store_id": store_id,
            "destination": destination,
            "event_id": event_id,
            "status": "pending",
            "attempts": prev["attempts"] + 1,
            "payload": payload,
            "last_error": error[:200],
        }


class PgExportLedger:
    """PostgreSQL export receipt ledger keyed by (space, store_id, destination, event_id)."""

    def __init__(self, db) -> None:
        self.db = db

    def is_delivered(self, destination: str, event_id: str, store_id: str) -> bool:
        from app.services import full

        row = self.db.execute(
            """SELECT status FROM trace_exports
               WHERE space=%s AND store_id=%s AND destination=%s AND event_id=%s""",
            (full.space(), store_id, destination, event_id),
        ).fetchone()
        return bool(row and row["status"] == "delivered")

    def mark_delivered(self, destination: str, event_id: str, store_id: str, payload: dict[str, Any]) -> None:
        from psycopg.types.json import Jsonb
        from app.services import full

        self.db.execute(
            """INSERT INTO trace_exports(space, store_id, destination, event_id, status, attempts, payload, last_error, updated)
               VALUES (%s,%s,%s,%s,'delivered',1,%s,'',now())
               ON CONFLICT (space, store_id, destination, event_id)
               DO UPDATE SET status='delivered', attempts=trace_exports.attempts+1, last_error='', updated=now()""",
            (full.space(), store_id, destination, event_id, Jsonb(payload)),
        )

    def mark_failed(self, destination: str, event_id: str, store_id: str, payload: dict[str, Any], error: str) -> None:
        from psycopg.types.json import Jsonb
        from app.services import full

        self.db.execute(
            """INSERT INTO trace_exports(space, store_id, destination, event_id, status, attempts, payload, last_error, updated)
               VALUES (%s,%s,%s,%s,'pending',1,%s,%s,now())
               ON CONFLICT (space, store_id, destination, event_id)
               DO UPDATE SET status='pending', attempts=trace_exports.attempts+1, last_error=excluded.last_error, updated=now()""",
            (full.space(), store_id, destination, event_id, Jsonb(payload), error[:200]),
        )


def http_sender(url: str, payload: dict[str, Any], timeout: float = 2.0) -> None:
    """Send a redacted JSON payload with no business auth headers or cookies."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if resp.status >= 400:
            raise RuntimeError(f"export http {resp.status}")


def deliver_events(
    ledger: Ledger,
    events: list[dict[str, Any]],
    destination: str,
    *,
    enabled: bool = False,
    sender: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Deliver redacted events idempotently. Never raises or alters business state."""
    if not enabled:
        return {"enabled": False, "destination": destination, "delivered": 0, "skipped_duplicate": 0, "failed": 0}
    delivered = 0
    skipped = 0
    failed = 0
    seen_batch: set[tuple[str, str]] = set()
    for raw in events:
        payload = serialize_export_event(raw)
        event_id = str(payload.get("event_id") or "")
        store_id = str(payload.get("store_id") or "")
        if not event_id or not store_id:
            failed += 1
            continue
        batch_key = (store_id, event_id)
        if batch_key in seen_batch or ledger.is_delivered(destination, event_id, store_id):
            skipped += 1
            continue
        seen_batch.add(batch_key)
        try:
            if sender is None:
                raise RuntimeError("no export sender configured")
            sender(payload)
            ledger.mark_delivered(destination, event_id, store_id, payload)
            delivered += 1
        except (OSError, RuntimeError, urllib.error.URLError, ValueError) as exc:
            ledger.mark_failed(destination, event_id, store_id, payload, str(exc))
            failed += 1
    return {
        "enabled": True,
        "destination": destination,
        "delivered": delivered,
        "skipped_duplicate": skipped,
        "failed": failed,
    }
