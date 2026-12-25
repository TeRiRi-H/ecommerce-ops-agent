"""Read-only benchmark manifest, rule-mode evaluation runs, traces, and review records."""
from __future__ import annotations

from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from app.api.routers.tasks import Token
from app.services import full, task_store as tasks
from app.services.accounts import Identity
from app.services.evaluation.scoring import load_manifest, run_benchmark, validate_manifest
from app.services.evaluation.trace import build_task_trace, load_task_trace

router = APIRouter(prefix="/evaluation", tags=["evaluation"])


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suite: Literal["xingfan"] = "xingfan"
    split: Literal["all", "baseline", "dev", "holdout"] = "all"
    store_id: str | None = None
    categories: list[str] | None = None


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    store_id: str
    run_id: str = Field(min_length=1, max_length=64)
    case_id: str = Field(min_length=1, max_length=64)
    verdict: Literal["confirmed_failure", "false_positive", "needs_more_evidence"]
    note: str = Field(default="", max_length=400)


@router.get("/manifest")
def get_manifest(user: Identity):
    del user  # Public metadata only; zero customer or credential data.
    manifest = load_manifest()
    check = validate_manifest(manifest)
    return {
        "name": manifest.get("name", "Xingfan-Eval"),
        "version": manifest.get("version", "1.0"),
        "snapshot": manifest.get("snapshot"),
        "description": manifest.get("description", ""),
        **check,
    }


@router.post("/run")
def execute_benchmark(body: RunRequest, user: Identity):
    if user.mode == "full":
        if not body.store_id:
            raise HTTPException(422, "Full 模式需指定 store_id")
        full.authorize(user, body.store_id, "evaluate")
    elif body.store_id:
        user.check(body.store_id)
    report = run_benchmark(
        mode="rules",
        split=body.split,
        categories=body.categories,
    )
    if user.mode == "full" and body.store_id:
        run_id = uuid4().hex
        with full.database() as db:
            summary = {k: v for k, v in report.items() if k != "results"}
            db.execute(
                """INSERT INTO eval_runs(space, store_id, run_id, mode, suite, dataset_digest, config, summary, items)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    full.space(), body.store_id, run_id, report["mode"], report["suite"],
                    report["dataset_digest"], Jsonb({"split": body.split, "categories": body.categories}),
                    Jsonb(summary), Jsonb(report["results"]),
                ),
            )
        report["run_id"] = run_id
    return report


@router.get("/traces/{task_id}")
def get_trace(task_id: str, user: Identity, store_id: str = Query(default="store_001")):
    if user.mode != "full":
        user.check(store_id)
        if task_id not in ("team", "simple"):
            raise HTTPException(404, "示例 Trace 不存在")
        runs = [
            {"run_id": "0", "parent_id": None, "resume_of": None, "role": "supervisor", "state": "completed",
             "detail": {"label": "汇总核验", "started_at": "2026-12-13T08:00:00+00:00", "ended_at": "2026-12-13T08:00:01+00:00"}},
        ]
        if task_id == "team":
            runs.extend([
                {"run_id": "1", "parent_id": "0", "resume_of": None, "role": "analytics", "state": "completed",
                 "detail": {"tool": "sales", "skill": "gmv_attribution", "started_at": "2026-12-13T08:00:00+00:00", "ended_at": "2026-12-13T08:00:01+00:00"}},
                {"run_id": "2", "parent_id": "0", "resume_of": None, "role": "product", "state": "completed",
                 "detail": {"tool": "products", "skill": "product_rank", "started_at": "2026-12-13T08:00:00+00:00", "ended_at": "2026-12-13T08:00:01+00:00"}},
                {"run_id": "3", "parent_id": "0", "resume_of": None, "role": "inventory", "state": "completed",
                 "detail": {"tool": "inventory", "skill": "inventory_alert", "started_at": "2026-12-13T08:00:00+00:00", "ended_at": "2026-12-13T08:00:01+00:00"}},
            ])
        return build_task_trace(
            {"task_id": task_id, "store_id": store_id, "state": "completed", "spec": {"binding": {"engine": "rules", "version": 0}}},
            runs,
            [{"seq": 1, "created": "2026-12-13T08:00:00+00:00", "payload": {"state": "queued"}},
             {"seq": 2, "created": "2026-12-13T08:00:01+00:00", "payload": {"state": "completed"}}],
            {"models": 0},
            role=user.role,
        )

    with full.database() as db:
        task = full.task_row(db, task_id)
        full.authorize(user, task["store_id"])
        return load_task_trace(db, task, user)


@router.post("/reviews", status_code=201)
def record_review(body: ReviewRequest, token: Token, user: Identity):
    full.authorize(user, body.store_id, "evaluate")
    with full.database() as db:
        def apply():
            exists = db.execute(
                """SELECT 1 FROM eval_runs WHERE space=%s AND store_id=%s AND run_id=%s""",
                (full.space(), body.store_id, body.run_id),
            ).fetchone()
            if not exists:
                raise HTTPException(404, "评测记录不存在")
            db.execute(
                """INSERT INTO eval_reviews(space, store_id, run_id, case_id, reviewer, verdict, note)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (space, store_id, run_id, case_id, reviewer)
                   DO UPDATE SET verdict=excluded.verdict, note=excluded.note, created=now()""",
                (full.space(), body.store_id, body.run_id, body.case_id, user.name, body.verdict, body.note),
            )
            return {"run_id": body.run_id, "case_id": body.case_id, "verdict": body.verdict, "reviewer": user.name}

        return tasks.command(db, user, body.store_id, "evaluation.review", token, body.model_dump(), apply)
