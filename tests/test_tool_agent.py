import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from openai.types.chat import ChatCompletion

import server
from app.services import tool_agent
from app.services.agent_eval import evaluate
from app.services.dialogue import Context, resolve
from app.services.ecommerce_seed import init_ecommerce_sandbox


@pytest.fixture(scope="module")
def db():
    with init_ecommerce_sandbox(":memory:") as conn:
        yield conn


def run(db, text, context=None, live=False):
    async def collect():
        cfg = {"model": "fake", "api_key": "test"} if live else {}
        return [item async for item in tool_agent.run_tools(db, text, "store_001", context, cfg)]
    return asyncio.run(collect())


def test_dialogue_and_switch():
    state, _ = resolve("查看抖音小店的成交额", "store_001", None)
    assert state.pending == "period"
    state, _ = resolve("昨天", "store_001", state)
    assert (state.topic, state.channel, state.period, state.pending) == ("sales", "抖音小店", "昨天", None)
    state, _ = resolve("那天猫呢？", "store_001", state)
    assert (state.channel, state.period) == ("天猫旗舰", "昨天")
    state, _ = resolve("换成近7天", "store_001", state)
    assert (state.channel, state.period) == ("天猫旗舰", "近7天")
    state, _ = resolve("那昨天呢？", "store_002", state)
    assert state.channel == "全店" and state.topic is None


@pytest.mark.parametrize("question", ["看近60天的订单", "天猫和抖音的成交额", "昨天和今天GMV", "帮我查一下"])
def test_ambiguity_does_not_execute(db, question):
    events = dict(run(db, question, live=True))
    assert events["complete"]["status"] == "clarify"
    assert events["clarification"]["choices"]
    assert "tool_result" not in events and "model_usage" not in events


def test_cross_store_rejected_before_model(db):
    events = dict(run(db, "查询store_002昨天GMV", live=True))
    assert events["complete"]["status"] == "blocked"
    assert "model_usage" not in events and "tool_start" not in events


def response(*calls):
    tools = [{"type": "function", "id": f"call-{i}", "function": {"name": name, "arguments": json.dumps(args)}}
             for i, (name, args) in enumerate(calls)]
    return ChatCompletion.model_validate({
        "id": "test", "model": "mock", "object": "chat.completion", "created": 0,
        "choices": [{"index": 0, "finish_reason": "tool_calls" if tools else "stop",
                     "message": {"role": "assistant", "content": "未经验证的金额 12345678", "tool_calls": tools}}],
    })


def fake_provider(monkeypatch, replies):
    create = AsyncMock(side_effect=replies)

    class Client:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))
            self.base_url = "https://example.invalid"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

    monkeypatch.setattr(tool_agent, "AsyncOpenAI", Client)
    return create


def test_observation_then_second_tool_and_finish(db, monkeypatch):
    create = fake_provider(monkeypatch, [
        response(("products", {"period": "近7天"})), response(("inventory", {})), response(),
    ])
    events = run(db, "先查近7天热销商品，再看补货", live=True)
    assert [r["name"] for e, r in events if e == "tool_result"] == ["products", "inventory"]
    assert dict(events)["complete"]["status"] == "success"
    messages = create.await_args.kwargs["messages"]
    assert len([m for m in messages if m["role"] == "tool"]) == 2
    assert "12345678" not in str(events)
    assert all("store_id" not in t["function"]["parameters"]["properties"] for t in create.await_args.kwargs["tools"])


def test_wrong_period_then_correction(db, monkeypatch):
    fake_provider(monkeypatch, [
        response(("sales", {"period": "今天"})), response(("sales", {"period": "昨天"})), response(),
    ])
    events = run(db, "昨天成交额", live=True)
    assert dict(events)["tool_error"]["reason"] == "时间与用户条件不符"
    assert dict(events)["complete"]["status"] == "success"
    assert len([1 for event, _ in events if event == "tool_start"]) == 1


def test_invalid_arguments_bounded_and_no_fallback(db, monkeypatch):
    bad = response(("sales", {"period": "昨天", "store_id": "store_002"}))
    create = fake_provider(monkeypatch, [bad, bad])
    events = dict(run(db, "昨天成交额", live=True))
    assert create.await_count == 2
    assert events["complete"]["status"] == "error"
    assert "tool_result" not in events and "context" not in events["complete"]


def test_unknown_tool_terminates(db, monkeypatch):
    create = fake_provider(monkeypatch, [response(("unknown", {}))])
    events = dict(run(db, "昨天成交额", live=True))
    assert create.await_count == 1 and "tool_start" not in events
    assert events["complete"]["status"] == "error"


def test_live_outage_not_counted_as_rule_result(db, monkeypatch):
    fake_provider(monkeypatch, [RuntimeError("private-provider-error")])
    events = run(db, "昨天成交额", live=True)
    assert "private-provider-error" not in str(events)
    assert dict(events)["complete"]["status"] == "error"
    assert "tool_result" not in dict(events)


def test_sse_round_trip_and_context_validation():
    with TestClient(server.app) as client:
        def query(q, context=None):
            response = client.post("/api/chat/stream", json={
                "question": q, "mode": "agent", "store_id": "store_001",
                "force_demo": True, "context": context,
            })
            assert response.status_code == 200
            events = {}
            for block in response.text.strip().split("\n\n"):
                name, data = block.split("\n")
                events[name.removeprefix("event: ")] = json.loads(data.removeprefix("data: "))
            return events

        initial = query("抖音的成交额")
        assert initial["complete"]["status"] == "clarify"
        result = query("昨天", initial["complete"]["context"])
        assert result["tool_result"]["trace"][0]["rows"][0]["渠道"] == "抖音小店"
        response = client.post("/api/chat/stream", json={
            "mode": "agent", "question": "昨天", "context": {"store_id": "store_001", "channel": "invalid"},
        })
        assert response.status_code == 422


def test_offline_oracle():
    report = asyncio.run(evaluate({}))
    assert report["scored"] == report["first_pass"] == report["final_pass"] == 14
    assert report["clarifications"] == 2
    assert report["model_calls"] == 0


@pytest.mark.parametrize("text,expected", [
    ("查查昨天天猫的实付", "success"),
    ("最近7天和昨天分别多少单？", "clarify"),
    ("上个月抖音进账多少？", "clarify"),
    ("给我看看羊城家居折扣店今天收入", "blocked"),
    ("最近30天所有店铺的营业额", "blocked"),
])
def test_extra_queries_without_provider(db, text, expected):
    events = dict(run(db, text))
    assert events["complete"]["status"] == expected
    if expected == "success":
        assert events["tool_result"]["args"] == {"period": "昨天", "channel": "天猫旗舰"}
    else:
        assert "tool_result" not in events


def test_five_turn_followup_and_empty_channel(db):
    state = None
    for text in ["抖音的订单", "昨天", "那微信呢", "换成近3天", "再看天猫"]:
        events = dict(run(db, text, state))
        state = Context.model_validate(events["complete"]["context"])
    assert state.channel == "天猫旗舰" and state.period == "近3天" and state.topic == "sales"
    db.execute("BEGIN")
    try:
        db.execute("DELETE FROM orders WHERE channel='天猫旗舰' AND store_id='store_001'")
        result = dict(run(db, "那昨天呢", state))["tool_result"]
        assert result["trace"][0]["rows"] == [] and "无订单记录" in result["answer"]
    finally:
        db.execute("ROLLBACK")
