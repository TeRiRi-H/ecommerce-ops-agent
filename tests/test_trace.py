"""Unit and optional Full integration tests for local trace, cost bounds, and redacted export."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.services.evaluation.export import (
    MemoryExportLedger,
    deliver_events,
    http_sender,
    serialize_export_event,
)
from app.services.evaluation.trace import build_task_trace, merge_active_ms, sanitize_trace


def test_parallel_active_and_wait_timing_separated():
    task = {
        "task_id": "t-1",
        "store_id": "store_001",
        "state": "completed",
        "created": "2026-12-25T00:00:00+00:00",
        "spec": {"binding": {"engine": "pi", "version": 2}, "traceparent": "00-11111111111111111111111111111111-2222222222222222-01"},
    }
    runs = [
        {
            "run_id": "r-root",
            "parent_id": None,
            "resume_of": None,
            "role": "supervisor",
            "state": "completed",
            "detail": {"started_at": "2026-12-25T00:00:00+00:00", "ended_at": "2026-12-25T00:00:01+00:00"},
        },
        # Two parallel child runs overlap from 00:00:01 to 00:00:04 (3s merged, not 6s).
        {
            "run_id": "r-p",
            "parent_id": "r-root",
            "resume_of": None,
            "role": "product",
            "state": "completed",
            "detail": {"tool": "products", "skill": "product_rank", "started_at": "2026-12-25T00:00:01+00:00", "ended_at": "2026-12-25T00:00:04+00:00"},
        },
        {
            "run_id": "r-i",
            "parent_id": "r-root",
            "resume_of": None,
            "role": "inventory",
            "state": "completed",
            "detail": {"tool": "inventory", "skill": "inventory_alert", "started_at": "2026-12-25T00:00:01+00:00", "ended_at": "2026-12-25T00:00:04+00:00"},
        },
        # Resumed run after approval wait (00:00:14 -> 00:00:16, 2s).
        {
            "run_id": "r-resume",
            "parent_id": "r-root",
            "resume_of": "r-i",
            "role": "supervisor",
            "state": "completed",
            "detail": {"started_at": "2026-12-25T00:00:14+00:00", "ended_at": "2026-12-25T00:00:16+00:00"},
        },
    ]
    events = [
        {"seq": 1, "created": "2026-12-25T00:00:00+00:00", "payload": {"state": "queued"}},
        {"seq": 2, "created": "2026-12-25T00:00:04+00:00", "payload": {"state": "waiting_approval"}},
        {"seq": 3, "created": "2026-12-25T00:00:14+00:00", "payload": {"state": "running"}},
        {"seq": 4, "created": "2026-12-25T00:00:16+00:00", "payload": {"state": "completed"}},
    ]
    usage = {
        "models": 2,
        "attempts": [
            {"attempt": 1, "run_id": "r-p", "role": "product", "requested": "deepseek", "actual": "deepseek",
             "ms": 500, "input": 100, "output": 50, "price_version": "2026-12", "cost_micro": 150},
            {"attempt": 2, "run_id": "r-i", "role": "inventory", "requested": "deepseek", "actual": "deepseek",
             "ms": 600, "input": 120, "output": 40},  # Missing price_version & cost_micro
        ],
    }
    actions = [{"action_key": "submit:v1", "spent": 0, "receipt": {"status": "submitted", "plan": "PL-1", "version": 1}}]
    trace = build_task_trace(task, runs, events, usage, actions)
    assert trace["timing"]["wall_ms"] == 16000
    assert trace["timing"]["wait_ms"] == 10000
    assert trace["timing"]["active_ms"] == 6000
    assert merge_active_ms([(1000, 4000), (2000, 5000), (6000, 7000)]) == 5000
    assert trace["cost"]["status"] == "unknown"
    assert trace["cost"]["total_cost_micro"] is None
    assert trace["cost"]["unknown_count"] == 1
    assert trace["trace_id"] == "11111111111111111111111111111111"
    assert any(x["kind"] == "recovery" and x["resume_of"] == "r-i" for x in trace["approvals_and_recovery"])
    assert "tool:products" in trace["evidence_refs"]
    assert "tool:inventory" in trace["evidence_refs"]


def test_sanitize_and_export_strip_secrets_and_private_reasoning():
    dirty = {
        "event_id": "ev-1",
        "store_id": "store_001",
        "task_id": "t-1",
        "status": "completed",
        "api_key": "sk-secret123456789",
        "authorization": "Bearer abcdefghijklmnop",
        "headers": {"X-LLM-API-Key": "sk-headerkey999"},
        "private_reasoning": "internal chain of thought",
        "raw_messages": [{"role": "user", "content": "sensitive"}],
        "note": "leak sk-inline987654321 and Bearer zzzzzzzzzz",
    }
    clean = sanitize_trace(dirty)
    serialized = json.dumps(clean)
    assert "sk-secret123456789" not in serialized
    assert "sk-inline987654321" not in serialized
    assert "abcdefghijklmnop" not in serialized
    assert "internal chain of thought" not in serialized
    assert "raw_messages" not in clean
    assert "headers" not in clean

    exported = serialize_export_event(dirty)
    assert set(exported) <= {
        "event_id", "trace_id", "task_id", "store_id", "kind", "engine", "status",
        "wall_ms", "active_ms", "wait_ms", "tokens", "cost_micro", "cost_status",
        "failure_category", "evidence_refs", "occurred_at",
    }
    assert "note" not in exported
    assert "api_key" not in exported


def test_export_disabled_by_default_and_deduped_across_outage():
    received: list[dict] = []
    ledger = MemoryExportLedger()
    events = [
        {"event_id": "ev-1", "store_id": "store_001", "task_id": "t-1", "status": "completed",
         "api_key": "sk-never-sent-12345", "private_reasoning": "secret-cot", "cost_status": "unknown"},
        {"event_id": "ev-2", "store_id": "store_001", "task_id": "t-1", "status": "partial", "cost_status": "known", "cost_micro": 120},
    ]

    # Disabled by default: zero outbound traffic.
    off = deliver_events(ledger, events, "test-sink", enabled=False, sender=received.append)
    assert off["enabled"] is False and off["delivered"] == 0 and received == []

    # Outage: local delivery succeeds with pending ledger entries and never raises.
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            assert "Authorization" not in self.headers
            assert "api_key" not in body and "private_reasoning" not in body
            received.append(body)
            self.send_response(202)
            self.end_headers()

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/ingest"

    # Before server listens: simulated refused/down endpoint.
    outage = deliver_events(ledger, events, "test-sink", enabled=True, sender=lambda p: http_sender("http://127.0.0.1:1/down", p, timeout=0.3))
    assert outage["failed"] == 2 and outage["delivered"] == 0
    assert ledger.rows[("store_001", "test-sink", "ev-1")]["status"] == "pending"

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # Deliver twice including duplicate ev-1 in same batch and across runs.
        res1 = deliver_events(ledger, [events[0], events[0], events[1]], "test-sink", enabled=True,
                              sender=lambda p: http_sender(url, p, timeout=2.0))
        res2 = deliver_events(ledger, events, "test-sink", enabled=True,
                              sender=lambda p: http_sender(url, p, timeout=2.0))
    finally:
        server.shutdown()
        server.server_close()

    assert res1["delivered"] == 2 and res1["skipped_duplicate"] == 1 and res1["failed"] == 0
    assert res2["delivered"] == 0 and res2["skipped_duplicate"] == 2 and res2["failed"] == 0
    assert [item["event_id"] for item in received] == ["ev-1", "ev-2"]


def test_fixed_model_no_fallback_and_hard_budget_zero_calls(monkeypatch):
    """Verify fixed-model failure does not fall back and unpriceable hard budget blocks calls."""
    from types import SimpleNamespace
    from app.services.runtime import models

    cfg = models.get_settings()
    monkeypatch.setenv("FULL_KEY_TRACE", "fixture-only")
    monkeypatch.setattr(cfg, "demo_mode_only", False)
    monkeypatch.setattr(cfg, "full_models", {
        "primary": {"model": "primary", "base_url": "http://127.0.0.1:1", "enabled": True,
                    "stores": ["store_001"], "verified": list(models.REQUIRED), "credential": "FULL_KEY_TRACE"},
        "backup": {"model": "backup", "base_url": "http://127.0.0.1:1", "enabled": True,
                   "stores": ["store_001"], "verified": list(models.REQUIRED), "credential": "FULL_KEY_TRACE"},
    })
    calls: list[str] = []
    monkeypatch.setattr(models, "reserve", lambda job, **kw: {"models": 1})
    monkeypatch.setattr(models, "record", lambda *a, **kw: None)
    monkeypatch.setattr(models, "invoke", lambda p, start: (calls.append(p["model"]) or {"error": "rate_limit"}))

    job = {
        "task_id": "t-fix",
        "store_id": "store_001",
        "spec": {"binding": {
            "version": 1,
            "config": {"default": "primary", "roles": {}, "fallback": "backup"},
            "profiles": {k: models.fingerprint(v) for k, v in cfg.full_models.items()},
        }},
    }
    with pytest.raises(models.Stop, match="rate_limit"):
        models.propose(job, "inventory", {"run_id": "r1"}, fixed=True)
    assert calls == ["primary"]

    # Hard budget enabled without price -> zero invoke calls.
    calls.clear()
    monkeypatch.setattr(cfg, "full_cost_limit_micro", 100)
    with pytest.raises(models.Stop, match="费用上限无法核定"):
        models.propose(job, "inventory", {"run_id": "r2"}, fixed=True)
    assert calls == []
    assert isinstance(SimpleNamespace(ok=True), SimpleNamespace)


def test_full_trace_tables_and_publisher_role(full_client):
    client, tokens = full_client
    assert "publisher" in tokens
    with __import__("app.services.full", fromlist=["database"]).database() as db:
        for table in ("trace_exports", "eval_runs", "eval_reviews"):
            assert db.execute("SELECT to_regclass(%s) AS t", (table,)).fetchone()["t"] == table
