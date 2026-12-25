"""Built-in declarative daily report workflow template."""
from __future__ import annotations

DAILY_REPORT_TEMPLATE: dict = {
    "name": "daily_report_v1",
    "inputs": ["store_id", "report_date"],
    "max_loops": 1,
    "nodes": [
        {"id": "trigger", "type": "trigger", "label": "固定窗口触发", "outputs": ["store_id", "report_date"]},
        {"id": "policy_ref", "type": "knowledge", "label": "引用有效制度", "depends_on": ["trigger"], "inputs": ["store_id"], "outputs": ["citations"]},
        {"id": "sales_fetch", "type": "tool", "tool": "sales", "label": "读取销售数据", "depends_on": ["trigger"], "inputs": ["store_id", "report_date"], "outputs": ["sales_summary"]},
        {"id": "stock_fetch", "type": "tool", "tool": "inventory", "label": "核验库存预警", "depends_on": ["trigger"], "inputs": ["store_id"], "outputs": ["stock_summary"]},
        {"id": "draft_report", "type": "agent", "label": "组装经营日报", "depends_on": ["policy_ref", "sales_fetch", "stock_fetch"], "inputs": ["citations", "sales_summary", "stock_summary"], "outputs": ["report_md"]},
        {"id": "human_approve", "type": "approval", "label": "主管审批确认", "depends_on": ["draft_report"], "inputs": ["report_md"], "outputs": ["approved"]},
        {"id": "save_file", "type": "file", "label": "保存日报文件", "depends_on": ["human_approve"], "inputs": ["report_md", "approved"], "outputs": ["report_uri"]},
    ],
}
