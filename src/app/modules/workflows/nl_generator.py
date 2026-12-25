"""Scenario D: natural-language workflow draft generation & weekly business report executor."""
from __future__ import annotations

import copy
from typing import Any

from app.modules.workflows.compiler import WorkflowCompileError, compile_workflow

WEEKLY_REPORT_TEMPLATE: dict[str, Any] = {
    "name": "weekly_report_v1",
    "inputs": ["store_id", "week_window"],
    "max_loops": 1,
    "nodes": [
        {"id": "schedule", "type": "trigger", "label": "每周一 09:00（草稿态不注册）", "outputs": ["store_id", "week_window"]},
        {"id": "sales_w", "type": "tool", "tool": "sales", "label": "上周销售汇总", "depends_on": ["schedule"], "inputs": ["store_id", "week_window"], "outputs": ["sales_data"]},
        {"id": "stock_w", "type": "tool", "tool": "inventory", "label": "库存风险扫描", "depends_on": ["schedule"], "inputs": ["store_id"], "outputs": ["stock_risk"]},
        {"id": "churn_w", "type": "tool", "tool": "crm_rfm", "label": "客户流失识别", "depends_on": ["schedule"], "inputs": ["store_id"], "outputs": ["churn_list"]},
        {"id": "write_report", "type": "file", "label": "生成 MinIO 报告", "depends_on": ["sales_w", "stock_w", "churn_w"], "inputs": ["sales_data", "stock_risk", "churn_list"], "outputs": ["report_uri"]},
        {"id": "anomaly_todo", "type": "command", "label": "异常时创建人工待办", "depends_on": ["write_report"], "inputs": ["stock_risk", "churn_list"], "condition": "has_anomaly", "outputs": ["todo_id"]},
    ],
}


def generate_nl_workflow_draft(instruction: str, *, store_id: str, allow_todo: bool = True) -> dict[str, Any]:
    """Generate an editable draft DSL without registering any live schedule."""
    text = (instruction or "").strip()
    if not text:
        raise ValueError("请输入工作流需求指令")
    if any(bad in text.lower() for bad in ("shell", "drop table", "跨店", "删除数据", "跳过审批")):
        raise WorkflowCompileError("指令包含越权或高风险动作，已拒绝生成")

    defn = copy.deepcopy(WEEKLY_REPORT_TEMPLATE)
    if "周一" in text and ("九点" in text or "9:00" in text or "9点" in text):
        cron = "0 9 * * MON"
    else:
        cron = "0 9 * * MON"
    defn["schedule_hint"] = cron
    if not allow_todo:
        defn["nodes"] = [n for n in defn["nodes"] if n["id"] != "anomaly_todo"]

    compiled = compile_workflow(defn)
    return {
        "store_id": store_id,
        "instruction": text,
        "draft_only": True,
        "schedule_registered": False,
        "cron_suggestion": cron,
        "definition": defn,
        "compiled": compiled,
        "requires_review_after_edit": True,
    }


class WeeklyReportRunner:
    """Executes weekly report windows idempotently; creates 1 todo only on anomalous windows."""

    def __init__(self) -> None:
        self.reports: dict[tuple[str, str], dict[str, Any]] = {}
        self.todos: dict[tuple[str, str], dict[str, Any]] = {}
        self.paused_stores: set[str] = set()

    def pause(self, store_id: str) -> None:
        self.paused_stores.add(store_id)

    def resume(self, store_id: str) -> None:
        self.paused_stores.discard(store_id)

    def run_window(
        self,
        store_id: str,
        window_key: str,
        *,
        sales_delta_pct: float = 0.0,
        stock_alerts: int = 0,
        churn_count: int = 0,
    ) -> dict[str, Any]:
        if store_id in self.paused_stores:
            return {"skipped": True, "reason": "workflow_paused", "report_written": False, "todo_created": False}

        key = (store_id, window_key)
        anomaly = (sales_delta_pct <= -15.0) or (stock_alerts > 0) or (churn_count > 0)
        report_new = key not in self.reports
        if report_new:
            self.reports[key] = {
                "store_id": store_id,
                "window_key": window_key,
                "uri": f"minio://xingfan-reports/{store_id}/{window_key}.md",
                "sales_delta_pct": sales_delta_pct,
                "stock_alerts": stock_alerts,
                "churn_count": churn_count,
                "anomaly": anomaly,
            }
        todo_new = False
        if anomaly and key not in self.todos:
            self.todos[key] = {
                "store_id": store_id,
                "window_key": window_key,
                "title": f"{window_key} 经营异常复核待办",
                "reason": f"销售变化 {sales_delta_pct}% · 低库存 {stock_alerts} · 流失 {churn_count}",
            }
            todo_new = True
        return {
            "skipped": False,
            "report_written": report_new,
            "todo_created": todo_new,
            "report": self.reports[key],
            "todo": self.todos.get(key),
        }
