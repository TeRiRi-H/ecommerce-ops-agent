"""Keep API tests independent of local accounts, sessions and saved plans."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app.config import get_settings


@pytest.fixture(autouse=True)
def isolated_workbench(tmp_path, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "workbench_db", str(tmp_path / "workbench.sqlite3"))
    monkeypatch.setattr(cfg, "workbench_mode", "auto")
    monkeypatch.setattr(cfg, "environment", "development")
    monkeypatch.setattr(cfg, "duckdb_path", ":memory:")
    monkeypatch.setattr(cfg, "demo_mode_only", True)
