"""Idempotent sandbox initialization for Demo (DuckDB + SQLite) and Full (PostgreSQL).

Re-running never deletes existing accounts, tasks, approvals, plans, or imported batches.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from app.services import accounts
from app.services.ecommerce_seed import init_ecommerce_sandbox

SNAPSHOT = date(2026, 12, 13)


def init_demo(db_path: str, duckdb_path: str) -> dict:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    if duckdb_path != ":memory:":
        Path(duckdb_path).parent.mkdir(parents=True, exist_ok=True)
    accounts.initialize(db_path)
    with init_ecommerce_sandbox(duckdb_path, as_of=SNAPSHOT) as conn:
        tables = [r[0] for r in conn.execute("SHOW TABLES").fetchall()]
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}
    with closing(sqlite3.connect(db_path)) as db:
        existing_tables = {
            r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        preserved = {
            table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("accounts", "sessions", "plan_events", "plan_quotes")
            if table in existing_tables
        }
    return {
        "mode": "demo",
        "snapshot": SNAPSHOT.isoformat(),
        "duckdb_path": duckdb_path,
        "workbench_db": db_path,
        "duckdb_counts": counts,
        "preserved_sqlite_counts": preserved,
    }


def init_full(seed_password: str = "") -> dict:
    from app.services import full

    full.migrate()
    created: list[str] = []
    if seed_password:
        if len(seed_password) < 12:
            raise SystemExit("--seed-password / XINGFAN_SEED_PASSWORD must be at least 12 characters")
        default_accounts = [
            ("operator", "operator", ["store_001", "store_002"]),
            ("reviewer", "reviewer", ["store_001", "store_002"]),
            ("maintainer", "maintainer", ["store_001", "store_002"]),
            ("publisher", "publisher", ["store_001", "store_002"]),
            ("admin", "admin", ["store_001", "store_002", "store_003"]),
        ]
        with full.database() as db:
            existing = {
                r["name"]
                for r in db.execute("SELECT name FROM identities WHERE space=%s", (full.space(),)).fetchall()
            }
        for name, role, stores in default_accounts:
            if name not in existing:
                full.provision(name, seed_password, role, stores)
                created.append(name)

    with full.database() as db:
        counts = {}
        for table in (
            "revisions", "identities", "tasks", "runs", "plans",
            "supply_batches", "knowledge_documents", "eval_runs", "rsi_releases",
        ):
            present = db.execute("SELECT to_regclass(%s) AS t", (table,)).fetchone()["t"]
            counts[table] = db.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"] if present else None
    return {"mode": "full", "created_accounts": created, "counts": counts}


def main() -> int:
    parser = argparse.ArgumentParser(description="Idempotent initializer for Demo or Full sandboxes")
    parser.add_argument("--mode", choices=("demo", "full"), default="demo")
    parser.add_argument("--db", default="data/workbench.sqlite3")
    parser.add_argument("--duckdb", default="data/ecommerce_sandbox.duckdb")
    parser.add_argument("--seed-password", default=os.getenv("XINGFAN_SEED_PASSWORD", ""))
    args = parser.parse_args()
    summary = init_demo(args.db, args.duckdb) if args.mode == "demo" else init_full(args.seed_password)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
