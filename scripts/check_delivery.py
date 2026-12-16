"""Exercise the two-account browser flow on a temporary PostgreSQL schema."""
import os
import secrets
import subprocess
import sys
import uuid

from psycopg import sql


def main():
    env = os.environ
    env.update(FULL_DSN=env["TEST_FULL_DSN"], FULL_SCHEMA="delivery_"+uuid.uuid4().hex,
               XINGFAN_DELIVERY=secrets.token_urlsafe(18), DEMO_MODE_ONLY="true",
               FULL_REDIS_URL=env.get("TEST_REDIS_URL",""), FULL_MODELS="{}", RATE_LIMIT_RPM="200",
               PYTHONPATH="src", WORKBENCH_DB="tmp/delivery.sqlite3", DUCKDB_PATH=":memory:")
    from app.services import full
    full.migrate()
    try:
        for role in ("operator","reviewer"):
            full.provision(role,env["XINGFAN_DELIVERY"],role,["store_001"])
        with subprocess.Popen([sys.executable,"-m","app.worker"]) as worker:
            try:
                return subprocess.call(["node","node_modules/@playwright/test/cli.js","test",
                                        "tests/delivery.spec.ts","--reporter=list"],cwd="frontend")
            finally:
                worker.terminate()
    finally:
        with full.database() as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(env["FULL_SCHEMA"])))


if __name__=="__main__":
    sys.exit(main())
