"""Bounded OpenAI-compatible tool calls. Business figures always come from guarded queries."""
from __future__ import annotations

import json
from contextlib import aclosing
from urllib.parse import urlparse
from typing import Any, AsyncIterator

import duckdb
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.services.agent_runner import _detect_demo_sql, _format_answer
from app.services.dialogue import Channel, Context, LABELS, PERIOD_RE, clarify, resolve
from app.services.harness.gateway import Gateway, Halt, MAX_ROUNDS, MAX_TOOLS
from app.services.planning.coverage import describe_stock, verify_stock
from app.services.runtime.pi import proposals
from app.services.skills_registry import get_skill_by_id
from app.services.sql_guard import execute_guarded_duckdb_query

Record = dict[str, Any]


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Dates(Empty):
    period: str = Field(pattern=PERIOD_RE, description="今天、昨天或近N天（1至30）")


class Sales(Dates):
    channel: Channel = "全店"


class Diagnosis(Empty):
    channel: Channel = "全店"


SIGNATURES = {
    "sales": (Sales, "查询实付GMV、订单数、退款额和客单价，支持指定渠道"),
    "channels": (Dates, "按渠道汇总支付单数、GMV与占比"),
    "products": (Sales, "按销售额排序的热销商品，支持指定渠道"),
    "members": (Sales, "新客、复购会员、VIP的支付单数与成交"),
    "inventory": (Empty, "全店实时低库存预警、可售天数与建议补货量"),
    "diagnose": (Diagnosis, "近七日GMV波动归因，拆解渠道和量价贡献"),
    "daily": (Dates, "生成当天或昨天的综合经营日报"),
}
TOOLS = [
    {"type": "function", "function": {
        "name": name, "description": desc, "parameters": schema.model_json_schema(),
    }}
    for name, (schema, desc) in SIGNATURES.items()
]
SKILLS = {"inventory": "inventory_alert", "diagnose": "gmv_attribution", "daily": "daily_report"}
TEMPLATES = {
    "sales": "GMV", "channels": "各渠道成交占比", "members": "会员分层",
    "products": "热销商品", "daily": "经营日报", "diagnose": "GMV归因", "inventory": "库存预警",
}


def arguments(name: str, state: Context) -> Record:
    if name == "inventory":
        return {}
    args = {}
    if name != "diagnose":
        args["period"] = state.period or ("今天" if name == "daily" else "近7天")
    if name in ("sales", "products", "members", "diagnose"):
        args["channel"] = state.channel
    return args


def validate(name: str, raw: str, state: Context) -> Record:
    if name not in SIGNATURES:
        raise ValueError("工具名不在允许列表内")
    try:
        args = SIGNATURES[name][0].model_validate_json(raw).model_dump()
    except ValidationError:
        raise ValueError("请核对参数名称、类型和范围") from None
    if state.period and "period" in args and args["period"] != state.period:
        raise ValueError("时间与用户条件不符")
    if "channel" in args and args["channel"] != state.channel:
        raise ValueError("渠道与用户条件不符")
    if name == "daily" and args["period"] not in ("昨天", "今天"):
        raise ValueError("日报仅支持今天或昨天")
    if name == "diagnose" and state.period not in (None, "近7天"):
        raise ValueError("归因需要近7天")
    return args


def execute_tool(conn: duckdb.DuckDBPyConnection, sid: str, name: str, args: Record) -> Record:
    """Only canonical argument values reach the templates. Never accept store_id or SQL from a tool."""
    period = args.get("period", "近7天")
    channel = args.get("channel", "全店")
    skill = get_skill_by_id(SKILLS.get(name, "adhoc_query"))
    prompt = period + TEMPLATES[name]
    intent, sql = _detect_demo_sql(prompt, skill, sid, channel=channel)
    if channel != "全店":
        if name == "diagnose":
            prompt += channel
        elif name == "sales":
            _, sql = _detect_demo_sql(period + "各渠道", skill, sid)
            sql = f"SELECT * FROM ({sql}) AS breakdown WHERE 渠道='{channel}'"
    res = execute_guarded_duckdb_query(conn, sql, sid)
    evidence = {}
    rows = res["rows"]
    if name == "sales" and channel != "全店" and res["ok"]:
        text = f"{period} **{channel}** 无订单记录。"
        if rows:
            row = rows[0]
            aov = f"¥{row['实付GMV']/row['支付单数']:,.2f}" if row["支付单数"] else "无支付订单"
            text = (f"{period} **{channel}** 实付 GMV **¥{row['实付GMV']:,.2f}**，"
                    f"支付 {row['支付单数']} 单，退款 ¥{row['退款额']:,.2f}，客单价 {aov}。")
    else:
        text, _ = _format_answer(conn, sid, skill, intent, res, evidence, prompt)
        if channel != "全店" and name in ("members", "products"):
            text = f"**{channel}** · " + text
    trace = [{"name": LABELS[name], **res}, *evidence.get("trace", [])]
    ok = all(step["ok"] for step in trace) and not evidence.get("issue")
    return {"name": name, "store_id": sid, "args": args, "ok": ok, "answer": text, "trace": trace}


async def model_steps(client: AsyncOpenAI, model: str, question: str, state: Context,
                      conn: duckdb.DuckDBPyConnection, gate: Gateway) -> AsyncIterator[tuple[str, Record]]:
    conditions = {"period": state.period, "channel": state.channel}
    if state.topic and (len(question.strip()) <= 9 or "呢" in question):
        conditions["topic"] = state.topic
    messages = [
        {"role": "system", "content": (
            "经营助手。必须使用工具查询，每次只选完成任务所需的工具，不要估算。"
            "若还需要其他数据，请继续调用工具。完成后输出结束。"
            "用户条件优先，topic只是路由提示。未指定渠道使用全店。日期按条件原样传入。"
            "不要重复调用，禁止读写其他店铺。"
        )},
        {"role": "user", "content": question + "\n当前条件 " + json.dumps(conditions, ensure_ascii=False)},
    ]
    repaired = False
    done = set()
    for _ in range(MAX_ROUNDS):
        gate.model()
        response = await client.chat.completions.create(
            model=model, messages=messages, tools=TOOLS, tool_choice="auto",
            temperature=0, max_tokens=320,
            extra_body={"thinking": {"type": "disabled"}}
            if urlparse(str(client.base_url)).hostname == "api.deepseek.com" else None,
        )
        usage = response.usage
        yield "model_usage", {"tokens": usage.total_tokens if usage else None}
        message = response.choices[0].message
        calls = message.tool_calls or []
        if not calls:
            if done:
                return
            if repaired:
                raise RuntimeError("no_call")
            repaired = True
            yield "tool_error", {"name": "", "reason": "模型未调用工具，已要求重新选择"}
            messages.append({"role": "user", "content": "请使用提供的 function calling 工具查询，禁止直接回答。"})
            continue
        if len(calls) + len(done) > MAX_TOOLS:
            raise RuntimeError("limit")
        messages.append(message.model_dump(include={"role", "content", "tool_calls"}, exclude_none=True))
        for call in calls:
            name = call.function.name
            try:
                args = validate(name, call.function.arguments, state)
                if name in done:
                    raise ValueError("该工具已执行，请结束或使用其他工具")
            except ValueError as exc:
                yield "tool_error", {"name": name if name in SIGNATURES else "", "reason": str(exc)}
                if repaired or name not in SIGNATURES:
                    raise RuntimeError("invalid_call") from None
                repaired = True
                observation = {"error": str(exc), "expected": arguments(name, state)}
            else:
                gate.tool(name)
                yield "tool_start", {"name": name, "args": args}
                gate.check()
                result = execute_tool(conn, state.store_id, name, args)
                yield "tool_result", result
                if not result["ok"]:
                    return
                done.add(name)
                observation = {"answer": result["answer"][:700], "rows": result["trace"][0]["rows"][:5]}
            messages.append({"role": "tool", "tool_call_id": call.id,
                             "content": json.dumps(observation, ensure_ascii=False, default=str)})
        if len(done) >= MAX_TOOLS:
            return
    if not done:
        raise RuntimeError("limit")


async def pi_steps(conn: duckdb.DuckDBPyConnection, question: str, state: Context,
                   cfg: Record, gate: Gateway) -> AsyncIterator[tuple[str, Record]]:
    start = {
        "api_key": cfg["api_key"], "base_url": cfg["base_url"], "model": cfg["model"],
        "tools": [item["function"] for item in TOOLS],
        "system": "用只读工具回答经营问题。按条件原样传参，需要多份证据时依次查询，完成即停止。",
        "question": question + "\n当前条件 " + state.model_dump_json(exclude={"store_id"}),
    }
    async with aclosing(proposals(start, gate)) as packets:
        async for packet in packets:
            kind = packet["kind"]
            if kind == "usage":
                yield "model_usage", {"tokens": packet.get("tokens")}
                continue
            if kind == "invalid":
                gate.repair()
                yield "tool_error", {"name": "", "reason": "工具提议无效，请核对参数"}
                continue
            if kind != "tool" or packet["name"] not in SIGNATURES:
                raise Halt("未知工具或事件")
            name = packet["name"]
            try:
                args = validate(name, json.dumps(packet["args"]), state)
            except ValueError as exc:
                gate.repair()
                yield "tool_error", {"name": name, "reason": str(exc)}
                packet["observation"] = {"error": str(exc), "expected": arguments(name, state)}
                continue
            gate.tool(name)
            yield "tool_start", {"name": name, "args": args}
            gate.check()
            result = execute_tool(conn, state.store_id, name, args)
            yield "tool_result", result
            if not result["ok"]:
                return
            packet["observation"] = {"answer": result["answer"][:700],
                                     "rows": result["trace"][0]["rows"][:5]}


async def _live_steps(conn, question, state, cfg, gate) -> AsyncIterator[tuple[str, Record]]:
    if cfg.get("engine") == "pi":
        async with aclosing(pi_steps(conn, question, state, cfg, gate)) as events:
            async for event in events:
                yield event
        return
    async with AsyncOpenAI(api_key=cfg["api_key"], base_url=cfg.get("base_url") or None,
                           max_retries=0, timeout=45) as client:
        async for event in model_steps(client, cfg["model"], question, state, conn, gate):
            yield event


def _conclusion(conn: duckdb.DuckDBPyConnection, state: Context, topics: list[str],
                outputs: list[Record], summary: Record) -> tuple[str, str]:
    answers = []
    missing = set(topics) - {item["name"] for item in outputs}
    gap = "缺少" + "、".join(LABELS[name] for name in sorted(missing)) if missing else ""
    if state.stock_review:
        report = verify_stock(conn, state.store_id, outputs)
        summary["stock_review"] = report
        answers.append(describe_stock(report))
        if report["status"] == "incomplete":
            gap = report["reason"]
    for item in outputs:
        if state.stock_review and item["name"] in ("products", "inventory"):
            # 不把其他渠道和非榜单商品的补货量混入本次结论。
            continue
        answers.append(item["answer"])
    return "\n\n".join(answers) or "未获得可核对的经营数据。", gap


async def run_tools(conn: duckdb.DuckDBPyConnection, question: str, sid: str, previous: Context | None,
                    cfg: Record, gate: Gateway | None = None) -> AsyncIterator[tuple[str, Record]]:
    """Common SSE contract for interactive use and replay. Never fall back to rules in a live score."""
    state, topics = resolve(question, sid, previous)
    live = bool(cfg.get("api_key")) and not cfg.get("force_demo")
    gate = gate or Gateway(lambda: True)
    mode = "pi" if cfg.get("engine") == "pi" else "live_llm" if live else "demo"
    summary = {"runtime_mode": mode, "run_id": gate.run_id}
    if mode == "pi" and not live:
        yield "notice", {"message": "Pi 未启用或缺少服务端模型配置"}
        yield "complete", {**summary, "status": "error", "stop_reason": "Pi 不可用"}
        return
    yield "skill_selected", {
        "skill_id": "agent", "skill_name": "Pi 调查" if mode == "pi" else "工具调用" if live else "本地规则",
        "trusted_store_id": sid, "category": "agent", "runtime_mode": mode, "model": cfg.get("model", ""),
    }
    # Preserve deterministic policy handling before sending anything to a provider.
    intent, _ = _detect_demo_sql(question, get_skill_by_id("adhoc_query"), sid)
    if "拦截演示" in intent or "隔离测试" in intent:
        yield "answer_delta", {"delta": "仅允许当前店铺的只读经营查询，请在顶部切换店铺或调整问题。"}
        yield "complete", {**summary, "status": "blocked", "stop_reason": "权限或查询范围受限"}
        return
    if not live and not topics and not state.pending:
        state.pending = "topic"
    if state.pending:
        prompt = clarify(state)
        yield "clarification", prompt
        yield "answer_delta", {"delta": prompt["question"]}
        yield "complete", {**summary, "status": "clarify", "context": state.model_dump(), "stop_reason": "等待补充条件"}
        return

    outputs = []
    status = "success"
    reason = ""
    try:
        if live:
            async with aclosing(_live_steps(conn, question, state, cfg, gate)) as events:
                async for event, data in events:
                    if event == "tool_result":
                        outputs.append(data)
                    yield event, data
        else:
            for name in topics:
                args = arguments(name, state)
                gate.tool(name)
                yield "tool_start", {"name": name, "args": args}
                gate.check()
                result = execute_tool(conn, sid, name, args)
                outputs.append(result)
                yield "tool_result", result
                if not result["ok"]:
                    break
    except Halt as exc:
        reason = str(exc)
    except Exception:
        # 外部 SDK、子进程和工具可能携带凭据，只向 SSE 发送固定分类。
        reason = "Pi 运行时或模型服务不可用" if mode == "pi" else "调查中断，无法继续查询"
    if not gate.authorize():
        yield "complete", {**summary, "status": "blocked", "stop_reason": "权限已撤销或请求已取消"}
        return
    text, gap = _conclusion(conn, state, topics, outputs, summary)
    reason = reason or gap
    if reason:
        status = "partial" if outputs else "error"
        yield "notice", {"message": reason}

    if not outputs:
        status = "error"
    elif any(not result["ok"] for result in outputs):
        status = "partial"
    for offset in range(0, len(text), 48):
        yield "answer_delta", {"delta": text[offset:offset + 48]}
    final = {**summary, "status": status, "tools": [r["name"] for r in outputs],
             "stop_reason": reason or ("已完成" if status == "success" else "缺少有效查询结果")}
    if status == "success":
        first = next((r for r in outputs if r["name"] == state.topic), outputs[0])
        state.topic = first["name"]
        state.period = first["args"].get("period", "近7天")
        state.channel = first["args"].get("channel", "全店")
        final["context"] = state.model_dump()
    yield "complete", final
