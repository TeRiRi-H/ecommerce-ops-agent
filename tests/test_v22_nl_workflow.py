"""v2.2 tests covering V56: NL workflow draft safety, no schedule before publish, and weekly report windows."""
from __future__ import annotations

import pytest

from app.modules.workflows.compiler import WorkflowCompileError
from app.modules.workflows.nl_generator import WeeklyReportRunner, generate_nl_workflow_draft


def test_v56_nl_draft_does_not_schedule_and_rejects_unsafe_instructions():
    draft = generate_nl_workflow_draft(
        "每周一上午九点分析上周销售、库存风险和流失，生成报告，异常时建待办",
        store_id="store_001",
    )
    assert draft["draft_only"] is True
    assert draft["schedule_registered"] is False
    assert draft["cron_suggestion"] == "0 9 * * MON"
    assert draft["requires_review_after_edit"] is True

    with pytest.raises(WorkflowCompileError, match="越权"):
        generate_nl_workflow_draft("跨店删除数据并跳过审批", store_id="store_001")


def test_v56_weekly_report_normal_anomaly_dedupe_and_pause():
    runner = WeeklyReportRunner()
    # Normal window: 1 report, 0 todos.
    n1 = runner.run_window("store_001", "2026-W51", sales_delta_pct=2.0, stock_alerts=0, churn_count=0)
    n2 = runner.run_window("store_001", "2026-W51", sales_delta_pct=2.0, stock_alerts=0, churn_count=0)
    assert n1["report_written"] is True and n1["todo_created"] is False
    assert n2["report_written"] is False and len(runner.todos) == 0

    # Anomaly window: 1 report, 1 deduplicated todo.
    a1 = runner.run_window("store_001", "2026-W52", sales_delta_pct=-20.0, stock_alerts=2, churn_count=1)
    a2 = runner.run_window("store_001", "2026-W52", sales_delta_pct=-20.0, stock_alerts=2, churn_count=1)
    assert a1["report_written"] is True and a1["todo_created"] is True
    assert a2["report_written"] is False and a2["todo_created"] is False
    assert len(runner.todos) == 1

    # Pause stops next window.
    runner.pause("store_001")
    paused = runner.run_window("store_001", "2026-W53", stock_alerts=3)
    assert paused["skipped"] is True and paused["report_written"] is False and paused["todo_created"] is False
