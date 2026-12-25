"""Tests for idempotent sandbox initialization and public read-only four-scenario isolation."""
from __future__ import annotations

import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings
from app.services import accounts
from server import app


def _load_init_module():
    path = Path(__file__).resolve().parents[1] / "scripts" / "initialize_sandbox.py"
    spec = importlib.util.spec_from_file_location("initialize_sandbox", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_initialize_sandbox_demo_is_idempotent_and_preserves_records(tmp_path):
    mod = _load_init_module()
    db_path = str(tmp_path / "wb.sqlite3")
    duck_path = str(tmp_path / "sandbox.duckdb")

    first = mod.init_demo(db_path, duck_path)
    assert first["mode"] == "demo"
    assert first["duckdb_counts"]["products"] > 0

    accounts.provision(db_path, "alice_op", "StrongPass!1234", "operator", ["store_001"])
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute(
            """INSERT INTO plan_events(space,store,plan,version,status,actor,note,snapshot,quantities,created)
               VALUES ('demo','store_001','PL-KEEP',1,'draft','alice_op','keep','[]','{}','2026-12-13T00:00:00Z')"""
        )

    second = mod.init_demo(db_path, duck_path)
    assert second["preserved_sqlite_counts"]["accounts"] == 1
    assert second["preserved_sqlite_counts"]["plan_events"] == 1
    assert second["duckdb_counts"]["orders"] == first["duckdb_counts"]["orders"]


def test_initialize_sandbox_demo_succeeds_without_optional_plan_quotes(tmp_path, monkeypatch):
    mod = _load_init_module()
    db_path = str(tmp_path / "wb_head.sqlite3")
    duck_path = str(tmp_path / "sandbox_head.duckdb")
    real_initialize = accounts.initialize

    def initialize_without_plan_quotes(path: str):
        real_initialize(path)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("DROP TABLE IF EXISTS plan_quotes")

    monkeypatch.setattr(mod.accounts, "initialize", initialize_without_plan_quotes)

    first = mod.init_demo(db_path, duck_path)
    assert set(first["preserved_sqlite_counts"].keys()) == {"accounts", "sessions", "plan_events"}
    assert "plan_quotes" not in first["preserved_sqlite_counts"]

    accounts.provision(db_path, "bob_op", "StrongPass!5678", "operator", ["store_001"])
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute(
            """INSERT INTO plan_events(space,store,plan,version,status,actor,note,snapshot,quantities,created)
               VALUES ('demo','store_001','PL-HEAD',1,'draft','bob_op','head','[]','{}','2026-12-13T00:00:00Z')"""
        )

    second = mod.init_demo(db_path, duck_path)
    assert "plan_quotes" not in second["preserved_sqlite_counts"]
    assert second["preserved_sqlite_counts"]["accounts"] == 1
    assert second["preserved_sqlite_counts"]["plan_events"] == 1


def test_public_demo_scenarios_and_preview_blocks_paid_calls(monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "environment", "production")
    monkeypatch.setattr(cfg, "pi_enabled", True)
    monkeypatch.setattr(cfg, "openai_api_key", "sk-server-must-not-be-used")
    monkeypatch.setattr(cfg, "demo_mode_only", False)

    with TestClient(app, client=("preview-visitor", 50000)) as client:
        res = client.get("/api/demo/scenarios?store_id=store_001")
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["paid_calls"] == 0 and data["shared_writes"] == 0
        assert len(data["data_date"]) == 10
        ids = [s["id"] for s in data["scenarios"]]
        assert ids == ["investigation", "restock", "recovery", "rsi", "overstock_a", "recall_b"]
        prov = {s["id"]: s["provenance"] for s in data["scenarios"]}
        assert prov["investigation"] == "本地规则实时计算"
        assert prov["restock"] == "本地规则实时计算"
        assert prov["recovery"] == "合成流程回放"
        assert prov["rsi"] == "合成流程回放"

        restock = next(s for s in data["scenarios"] if s["id"] == "restock")
        assert restock["restock"]["stock"] == 9
        assert restock["restock"]["incoming"] == 8
        assert restock["restock"]["pack"] == 12

        # Preview mode rejects Pi engine and ignores spoofed personal API keys.
        pi_res = client.post(
            "/api/chat/stream",
            headers={"X-LLM-API-Key": "sk-spoofed-1234567890"},
            json={"question": "昨天店里一共收到了多少实付金额？", "store_id": "store_001", "mode": "agent", "engine": "pi"},
        )
        assert pi_res.status_code == 403

        stream_res = client.post(
            "/api/chat/stream",
            headers={"X-LLM-API-Key": "sk-spoofed-1234567890"},
            json={"question": "昨天店里一共收到了多少实付金额？", "store_id": "store_001", "mode": "agent", "api_key": "sk-body-key-9999"},
        )
        assert stream_res.status_code == 200
        body = stream_res.text
        assert "event: model_usage" not in body
        assert "event: complete" in body
