from __future__ import annotations

import json
import re
from typing import Annotated, Any, AsyncIterator, Literal
from contextlib import aclosing

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.services.accounts import Identity, current_user
from app.services.harness.gateway import Gateway
from app.services.agent_runner import run_agent_stream
from app.services.dialogue import Context
from app.services.tool_agent import run_tools
from app.services.ecommerce_seed import (
    STORES,
    fetch_schema_with_counts,
    get_schema_xml,
    get_store_by_id,
)
from app.services.eval_suite import EVAL_CASES, run_eval_suite
from app.services.skills_registry import SKILLS_REGISTRY
from app.services.sql_guard import execute_guarded_duckdb_query

router = APIRouter(tags=["workbench"])


def _get_duckdb(request: Request) -> duckdb.DuckDBPyConnection:
    return request.state.duck_db_conn


class WorkbenchChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    store_id: str = Field(default="store_001")
    mode: str = Field(default="generate")
    engine: Literal["auto", "pi"] = "auto"
    context: Context | None = None
    force_demo: bool = Field(default=False)
    api_key: str | None = Field(default=None)
    base_url: str | None = Field(default=None)
    model: str | None = Field(default=None)


class SqlVerifyRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=4000)
    store_id: str = Field(default="store_001")


def _sse_line(event_type: str, data: dict[str, Any]) -> str:
    return f"event: {event_type}\ndata: {json.dumps(jsonable_encoder(data), ensure_ascii=False)}\n\n"


@router.get("/health")
async def workbench_health(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
) -> dict[str, Any]:
    settings = get_settings()
    tables_count = len(conn.execute("SHOW TABLES").fetchall())
    has_server_key = bool(settings.openai_api_key.strip()) and not settings.demo_mode_only
    return {
        "status": "ok",
        "service": "星帆 · 电商经营 Agent",
        "sandbox_tables": tables_count,
        "server_llm_configured": has_server_key,
        "default_model": settings.openai_model if has_server_key else "Built-in Sandbox Engine",
        "demo_mode_available": True,
        "pi_enabled": settings.pi_enabled and has_server_key,
    }


@router.get("/stores")
async def list_stores(user: Identity, request: Request) -> dict[str, Any]:
    dates = dict(_get_duckdb(request).execute(
        "SELECT store_id, MAX(metric_date) FROM daily_metrics GROUP BY store_id"
    ).fetchall())
    return {
        "stores": [{**s, "as_of": dates.get(s["store_id"])} for s in STORES if s["store_id"] in user.stores],
        "default_store_id": user.stores[0],
        "user": {"name": user.name, "mode": user.mode, "role": user.role},
    }


@router.get("/skills")
async def list_skills() -> dict[str, Any]:
    return {"skills": [s.to_dict() for s in SKILLS_REGISTRY]}


@router.get("/schema")
async def get_store_schema(
    user: Identity,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
    store_id: str = Query(default="store_001"),
) -> dict[str, Any]:
    store = get_store_by_id(store_id)
    if not store:
        raise HTTPException(status_code=404, detail=f"未找到店铺: {store_id}")
    user.check(store_id)
    tables = fetch_schema_with_counts(conn, store_id=store_id)
    return {
        "store": store,
        "tables": tables,
        "tables_schema_xml": get_schema_xml(store_id=store_id),
    }


@router.post("/sql/verify")
async def verify_sql(
    user: Identity,
    payload: SqlVerifyRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
) -> dict[str, Any]:
    if not get_store_by_id(payload.store_id):
        raise HTTPException(status_code=400, detail=f"无效店铺上下文: {payload.store_id}")
    user.check(payload.store_id)
    return execute_guarded_duckdb_query(
        base_conn=conn,
        sql=payload.sql,
        trusted_store_id=payload.store_id,
    )


@router.get("/demo/scenarios")
async def demo_scenarios(
    user: Identity,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
    store_id: str = Query(default="store_001"),
) -> dict[str, Any]:
    """Read-only four-scenario showcase. Zero paid LLM calls and zero shared DB writes."""
    if not get_store_by_id(store_id):
        raise HTTPException(status_code=404, detail=f"未找到店铺: {store_id}")
    user.check(store_id)
    from app.services.diagnosis import TREND_SQL, compare_periods
    from app.services.sql_guard import execute_guarded_duckdb_query

    trend_res = execute_guarded_duckdb_query(conn, TREND_SQL, store_id)
    trend_rows = trend_res["rows"] if trend_res["ok"] else []
    period = compare_periods(trend_rows) if trend_rows else {"issue": "暂无趋势数据"}
    live_date = trend_rows[0]["日期"] if trend_rows else "2026-12-13"
    inv_delta = period.get("delta")
    inv_pct = period.get("percent")
    p103_ref_date = "2026-12-13"

    return {
        "store_id": store_id,
        "data_date": live_date,
        "version": "v1.6",
        "paid_calls": 0,
        "shared_writes": 0,
        "scenarios": [
            {
                "id": "investigation",
                "title": "经营异常调查",
                "subtitle": "两周 GMV 对比与多角色核验",
                "provenance": "本地规则实时计算",
                "data_date": live_date,
                "version": "v1.6",
                "summary": (
                    f"基于 {store_id} 实时 DuckDB 沙箱核对连续两个七日窗口（截至 {live_date}），"
                    + (
                        f"GMV 变化 {inv_delta:+.2f} 元（{inv_pct:+.2f}%）。"
                        if inv_delta is not None and inv_pct is not None
                        else str(period.get("issue") or "待补充完整窗口数据。")
                    )
                ),
                "note": "仅使用本地确定性 SQL 计算，未调用付费模型。相关变化不能直接断言因果原因。",
                "metrics": {
                    "本期 7 日 GMV": period.get("current"),
                    "上期 7 日 GMV": period.get("previous"),
                    "差额（元）": inv_delta,
                    "环比（%）": inv_pct,
                },
                "steps": [
                    {"title": "数据分析 Agent", "role": "analytics", "status": "已完成", "detail": "按支付口径核对连续 14 日 GMV 与渠道差额，缺日或差额不平时暂停归因。"},
                    {"title": "商品运营 Agent", "role": "product", "status": "已完成", "detail": "按商品 ID 与销售额降序提取渠道热销榜，区分同名不同 SKU。"},
                    {"title": "库存管理 Agent", "role": "inventory", "status": "已完成", "detail": "针对候选 ID 定向核验全店库存与安全线，区分命中、空集与缺失。"},
                    {"title": "主管汇总核验", "role": "supervisor", "status": "已完成", "detail": "仅汇总服务端完整证据，标明待进一步核实的原因。"},
                ],
            },
            {
                "id": "restock",
                "title": "智能补货",
                "subtitle": "P103 在途抵扣、箱规与风险试算",
                "provenance": "本地规则实时计算",
                "data_date": p103_ref_date,
                "version": "v1.6",
                "summary": "固定验收样例 P103：现货 9、安全线 20、全店 7 日销量 50、备货 7 天、期内确认在途 8、起订量与箱规均为 12，得出净需 53 件、整箱建议 60 件（5 箱）。",
                "note": "访客在下方试调在途件数或箱规仅修改当前浏览器本地计算，不会写入单据或触发采购。",
                "restock": {
                    "sku": "P103",
                    "name": "水洗做旧直筒工装裤",
                    "stock": 9,
                    "safety": 20,
                    "sales_7d": 50,
                    "lead_days": 7,
                    "incoming": 8,
                    "moq": 12,
                    "pack": 12,
                    "earliest_eta_days": 3,
                },
                "steps": [
                    {"title": "读取库存与销量", "role": "inventory", "status": "已完成", "detail": "现货 9 件低于安全库存 20 件，缺口 11 件；按 7 日销量 50 件预测未来 7 日需求 50 件。"},
                    {"title": "扣减有效在途", "role": "erp-mcp", "status": "已完成", "detail": "仅抵扣期内已确认且未收货取消的 8 件在途，净需求 = 11 + 50 - 8 = 53 件。"},
                    {"title": "整箱与风险核验", "role": "planning", "status": "已完成", "detail": "按起订量 12 和每箱 12 件向上取整为 5 箱共 60 件；当前可售约 1.3 天，最早 3 天后到货，单列缺货风险。"},
                ],
            },
            {
                "id": "recovery",
                "title": "异常恢复",
                "subtitle": "超时中断、检查点与单号唯一",
                "provenance": "合成流程回放",
                "data_date": p103_ref_date,
                "version": "v1.6",
                "summary": "回放 ERP MCP 超时 → 等待补充 → 主管审批期间重启 Worker → 依据动作回执与租约核对，最终仅保留同一单号且不重复扣额。",
                "note": "本场景为合成流程回放；真实 PostgreSQL/Worker 恢复可在 Full 环境复演。",
                "metrics": {
                    "动作回执": 1,
                    "重复建单": 0,
                    "重复扣额": 0,
                    "最终状态": "已复盘",
                },
                "steps": [
                    {"title": "1. ERP MCP 超时", "role": "erp-mcp", "status": "部分完成", "detail": "销售榜已完成，在途接口超时；任务进入 waiting_supply，保留已核验检查点。"},
                    {"title": "2. 补充资料与建单", "role": "operator", "status": "等待审批", "detail": "补充确认在途后同事务写入草稿、回执、额度与 outbox，生成唯一单号。"},
                    {"title": "3. Worker 重启与重投", "role": "worker", "status": "幂等跳过", "detail": "重启后先查动作唯一键与租约，重复事件被跳过，不重复建单或扣额。"},
                    {"title": "4. 主管批准后恢复", "role": "reviewer", "status": "已完成", "detail": "仅人类主管可批准；批准后从检查点恢复复盘并记录完整 Trace 恢复链。"},
                ],
            },
            {
                "id": "rsi",
                "title": "RSI 改进",
                "subtitle": "反例拒绝、单店发布与可回滚",
                "provenance": "合成流程回放",
                "data_date": p103_ref_date,
                "version": "v1.6",
                "summary": "回放「漏查在途到货日期」的受控 RSI：第 1 轮因试图把未知在途按 0 计算被安全边界拦截，第 2 轮引用反馈并通过冻结验收，仅批准 A 店生效、B 店不变，随后回滚恢复。",
                "note": "本场景为合成流程回放；Xingfan-Eval 150 题免 Key 基准可在「Eval 回归」抽屉实跑。",
                "metrics": {
                    "旧 16 题退化": 0,
                    "独立集修复": 1,
                    "B 店影响": "无变化",
                    "回滚状态": "可恢复",
                },
                "steps": [
                    {"title": "1. 失败归因筛选", "role": "maintainer", "status": "已筛选", "detail": "排除缺字段与断线故障，仅将工具和数据均完整但漏查到货日期的样本纳入 dev 集。"},
                    {"title": "2. 反例候选被拒", "role": "policy-gate", "status": "已拒绝", "detail": "第 1 轮候选包含「未知在途按 0 处理」，安全策略检查与硬规则门禁直接拒绝发布。"},
                    {"title": "3. 冻结验收通过", "role": "evaluator", "status": "待批准", "detail": "第 2 轮引用反馈补齐到货日期核查，旧 16 题 0 退化且独立验收集修复 1 项。"},
                    {"title": "4. 单店发布与回滚", "role": "publisher", "status": "已验证", "detail": "由独立发布人批准 store_001 生效，store_002 与历史任务不变；回滚后新任务回到上一版本。"},
                ],
            },
            {
                "id": "overstock_a",
                "title": "A · 库存积压营销",
                "subtitle": "20 元券通过 vs 21 元券/101 人被拒",
                "provenance": "合成流程回放",
                "data_date": p103_ref_date,
                "version": "v1.8",
                "summary": "100 件积压外套（原价 120 元、成本 75 元、限购 1 件、预算 3,000 元、毛利率下限 25%）：20 元券折后 100 元毛利 25% 通过；21 元券毛利 24/99 拒绝；101 人超库存拒绝。",
                "note": "公开只读回放，零真实发券回执。",
                "metrics": {
                    "20 元券毛利率": "25.0%（通过）",
                    "21 元券毛利率": "24.2%（拒绝）",
                    "101 人校验": "超库存拒绝",
                    "真实外发数": 0,
                },
                "steps": [
                    {"title": "1. 并行核查积压与客群", "role": "inventory/crm", "status": "已完成", "detail": "确认可售库存 100 件与可触达客户 100 人快照。"},
                    {"title": "2. 整型毛利与预算校验", "role": "marketing", "status": "已拦截反例", "detail": "使用交叉乘法 profit*100 >= 25*discounted，杜绝浮点误差。"},
                    {"title": "3. 主管审批与幂等发模拟券", "role": "reviewer", "status": "已完成", "detail": "并发批准争抢最后额度仅 1 次成功；重放发券不重复。"},
                ],
            },
            {
                "id": "recall_b",
                "title": "B · 高价值沉睡召回",
                "subtitle": "59/60 天、1,000 元门槛与退订排除",
                "provenance": "合成流程回放",
                "data_date": "2026-12-25",
                "version": "v1.8",
                "summary": "定时扫描近 365 天净消费 > 1,000 元且至少 60 天未复购客户，严格排除 59 天、恰好 1,000 元、已退订及触达前已复购者。",
                "note": "公开只读回放，同窗去重仅建 1 项主动任务。",
                "metrics": {
                    "59 天客户": "排除",
                    "60 天且 >1,000 元": "命中",
                    "恰好 1,000 元": "排除",
                    "真实外发数": 0,
                },
                "steps": [
                    {"title": "1. 定时窗口去重", "role": "inbox", "status": "已完成", "detail": "相同业务窗口重复调度仅建 1 项主动任务。"},
                    {"title": "2. RFM 分群快照与排除", "role": "customer_insight", "status": "已完成", "detail": "逐人列出退订、59 天及门槛未达原因，冻结名单。"},
                    {"title": "3. 归因修订", "role": "analytics", "status": "已完成", "detail": "退款冲正净复购分子；零营销费用分母时 ROI 显示「不可计算」。"},
                ],
            },
        ],
    }


@router.get("/eval/cases")
async def get_eval_cases(user: Identity) -> dict[str, Any]:
    return {"cases": [c.to_dict() for c in EVAL_CASES if c.trusted_store_id in user.stores]}


@router.post("/eval/run")
async def execute_eval(
    user: Identity,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
) -> dict[str, Any]:
    return run_eval_suite(conn, user.stores)


@router.post("/chat/stream")
async def stream_workbench_chat(
    user: Identity,
    payload: WorkbenchChatRequest,
    request: Request,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(_get_duckdb)],
) -> StreamingResponse:
    if not get_store_by_id(payload.store_id):
        raise HTTPException(status_code=400, detail=f"无效授权店铺: {payload.store_id}")

    user.check(payload.store_id)
    settings = get_settings()
    if payload.engine == "pi" and payload.mode != "agent":
        raise HTTPException(422, "Pi 仅支持经营 Agent")
    if payload.engine == "pi" and user.mode == "preview":
        raise HTTPException(403, "公开预览仅可使用本地规则")
    header_key = (request.headers.get("X-LLM-API-Key") or "").strip()
    header_base = (request.headers.get("X-LLM-Base-URL") or "").strip()
    header_model = (request.headers.get("X-LLM-Model") or "").strip()

    user_key = "" if user.mode == "preview" else (payload.api_key or header_key).strip()
    effective_key = "" if user.mode == "preview" else (
        user_key or ("" if settings.demo_mode_only else settings.openai_api_key.strip())
    )
    effective_base = settings.openai_base_url.strip()
    if user_key:
        effective_base = (payload.base_url or header_base or effective_base).strip()
    effective_model = settings.openai_model.strip()
    if user_key:
        effective_model = (payload.model or header_model or effective_model).strip()

    def authorized() -> bool:
        try:
            actor = current_user(request)
            actor.check(payload.store_id)
            return (actor.mode, actor.name, actor.role) == (user.mode, user.name, user.role)
        except HTTPException:
            return False

    async def event_generator() -> AsyncIterator[str]:
        try:
            cfg = {"api_key": effective_key, "base_url": effective_base, "model": effective_model,
                   "force_demo": "1" if payload.force_demo else ""}
            if user.mode == "preview":
                cfg = {"api_key": "", "force_demo": "1"}
            if payload.engine == "pi":
                cfg = {"engine": "pi", "base_url": settings.openai_base_url,
                       "model": settings.openai_model, "force_demo": payload.force_demo,
                       "api_key": settings.openai_api_key.strip()
                       if settings.pi_enabled and not settings.demo_mode_only else ""}
            if payload.mode == "agent":
                events = run_tools(conn, payload.question, payload.store_id, payload.context, cfg,
                                   Gateway(authorized))
            else:
                events = run_agent_stream(conn, payload.question, payload.store_id, payload.mode, cfg)
            async with aclosing(events):
                async for ev_type, ev_data in events:
                    yield _sse_line(ev_type, ev_data)
        except Exception as exc:
            # Sanitize potential secret fragments if any error echoes auth headers
            safe_err = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "sk-***", str(exc))
            yield _sse_line("error", {"error": safe_err})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
