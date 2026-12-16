"""真实 Pi Agent Core 与本地 OpenAI 流式替身。仅监听随机回环端口。"""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import server
from app.config import get_settings
from app.services.ecommerce_seed import init_ecommerce_sandbox
from app.services.tool_agent import run_tools

ROOT = Path(__file__).resolve().parents[1]
sdk = pytest.mark.skipif(not (ROOT / "pi-runtime/node_modules/@earendil-works/pi-agent-core").exists(),
                         reason="先在 pi-runtime 执行 npm ci")
QUESTION = "先查近7天抖音热销商品，再看哪些需要补货"
PRODUCTS = ("products", {"period": "近7天", "channel": "抖音小店"})


@pytest.fixture(scope="module")
def db():
    with init_ecommerce_sandbox(":memory:") as conn:
        yield conn


@pytest.fixture
def provider():
    requests, replies = [], []

    class Model(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            reply = replies.pop(0) if replies else None
            delta = {"role": "assistant", "content": "private-123"}
            if reply:
                name, args = reply
                delta["tool_calls"] = [{"index": 0, "id": f"call_{len(requests)}", "type": "function",
                                        "function": {"name": name, "arguments": json.dumps(args)}}]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for part, why in [(delta, None), ({}, "tool_calls" if reply else "stop")]:
                data = {"id": "mock", "model": "stub", "object": "chat.completion.chunk",
                        "choices": [{"index": 0, "delta": part, "finish_reason": why}]}
                self.wfile.write(f"data: {json.dumps(data)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as http:
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            yield {"base_url": f"http://127.0.0.1:{http.server_port}/v1",
                   "api_key": "fixture-only", "model": "stub", "engine": "pi"}, requests, replies
        finally:
            http.shutdown()
            thread.join()


async def collect(db, cfg, question=QUESTION):
    return [e async for e in run_tools(db, question, "store_001", None, cfg)]


@sdk
def test_observe_then_continue(db, provider):
    cfg, requests, replies = provider
    replies.extend([PRODUCTS, ("inventory", {})])
    events = asyncio.run(collect(db, cfg))
    assert dict(events)["complete"]["runtime_mode"] == "pi"
    assert dict(events)["complete"]["status"] == "success"
    assert dict(events)["complete"]["stock_review"]["status"] in ("matched", "empty")
    assert [r["name"] for k, r in events if k == "tool_result"] == ["products", "inventory"]
    assert len(requests) == 3
    assert any(m["role"] == "tool" and "商品ID" in str(m) for m in requests[1]["messages"])
    assert "private-123" not in str(events) and "fixture-only" not in str(events)


@sdk
def test_omitted_inventory_is_partial(db, provider):
    cfg, _, replies = provider
    replies.append(PRODUCTS)
    final = dict(asyncio.run(collect(db, cfg)))["complete"]
    assert final["status"] == "partial"
    assert final["stock_review"]["status"] == "incomplete"
    assert "库存" in final["stop_reason"]


@sdk
def test_budget_and_scope(db, provider):
    cfg, requests, replies = provider
    replies.extend([PRODUCTS, ("inventory", {}), ("channels", {"period": "近7天"}),
                    ("members", PRODUCTS[1])])
    events = asyncio.run(collect(db, cfg))
    assert len(requests) == 4
    assert dict(events)["complete"]["tools"] == ["products", "inventory", "channels"]
    assert dict(events)["complete"]["stop_reason"] == "达到工具调用上限"
    blocked = asyncio.run(collect(db, cfg, "查 store_002 近7天的销售额"))
    assert dict(blocked)["complete"]["status"] == "blocked"
    assert len(requests) == 4


@sdk
def test_invalid_scope_is_not_stripped(db, provider):
    cfg, requests, replies = provider
    replies.extend([("inventory", {"store_id": "store_002"})] * 2)
    result = dict(asyncio.run(collect(db, cfg, "查询库存")))
    assert "tool_start" not in result and result["complete"]["status"] == "error"
    assert len(requests) == 2


@sdk
def test_revocation_and_disconnect(db, provider):
    from app.services.harness.gateway import Gateway

    cfg, requests, replies = provider
    replies.extend([PRODUCTS, PRODUCTS])

    async def interrupt(disconnect):
        allowed = True
        gate = Gateway(lambda: allowed)
        events = run_tools(db, QUESTION, "store_001", None, cfg, gate)
        async for name, data in events:
            assert name != "tool_result"
            if name == "tool_start":
                if disconnect:
                    await events.aclose()
                    return
                allowed = False
            if name == "complete":
                assert "撤销" in data["stop_reason"]

    asyncio.run(interrupt(False))
    asyncio.run(interrupt(True))
    assert len(requests) == 2


def test_pi_disabled_does_not_fall_back(monkeypatch):
    monkeypatch.setattr(get_settings(), "pi_enabled", False)
    with TestClient(server.app) as client:
        body = {"mode": "agent", "engine": "pi", "question": QUESTION}
        result = client.post("/api/chat/stream", json=body)
        assert "Pi 未启用" in result.text and "tool_start" not in result.text
        assert client.post("/api/chat/stream", json={**body, "engine": "other"}).status_code == 422
        monkeypatch.setattr(get_settings(), "environment", "production")
        assert client.post("/api/chat/stream", json=body).status_code == 403


@sdk
def test_pi_sse_uses_server_binding(monkeypatch, provider):
    cfg, requests, replies = provider
    settings = get_settings()
    monkeypatch.setattr(settings, "pi_enabled", True)
    monkeypatch.setattr(settings, "demo_mode_only", False)
    for name in ("base_url", "api_key", "model"):
        monkeypatch.setattr(settings, "openai_" + name, cfg[name])
    replies.extend([PRODUCTS, ("inventory", {})])
    with TestClient(server.app) as client:
        response = client.post("/api/chat/stream", headers={"X-LLM-Base-URL": "http://127.0.0.1:1"},
                               json={"mode": "agent", "engine": "pi", "question": QUESTION})
    assert len(requests) == 3 and response.text.count("event: complete") == 1
    final = json.loads(response.text.split("event: complete\ndata: ")[1])
    assert final["status"] == "success" and final["runtime_mode"] == "pi"
    assert final["stock_review"]["channel"] == "抖音小店"
    assert "fixture-only" not in response.text and "private-123" not in response.text


@sdk
def test_full_proposal(provider, monkeypatch):
    from app.services.runtime.models import invoke
    from app.services.tool_agent import TOOLS
    cfg, requests, replies = provider
    monkeypatch.setenv("FULL_KEY_TEST", cfg["api_key"])
    replies.append(PRODUCTS)
    result = invoke({**cfg, "credential": "FULL_KEY_TEST"},
                    {"run_id":"demo", "system":"select one", "question":QUESTION,
                     "tools":[t["function"] for t in TOOLS if t["function"]["name"] == "products"]})
    assert (result["name"], result["args"]) == PRODUCTS
    assert len(requests) == 1 and "private-123" not in str(result)
    assert requests[0]["tools"][0]["function"]["name"] == "products"


@sdk
def test_real_pi_and_mcp_review(full_client,provider,monkeypatch):
    from datetime import datetime,timedelta,timezone
    from app import worker
    from app.services.runtime import supervisor,models
    client, tokens = full_client
    cfg, requests, replies = provider
    monkeypatch.setenv("FULL_KEY_ERP",cfg["api_key"])
    monkeypatch.setattr(get_settings(),"demo_mode_only",False)
    monkeypatch.setattr(get_settings(),"full_models",{"deepseek":{
        "model":cfg["model"],"base_url":cfg["base_url"],"credential":"FULL_KEY_ERP","enabled":True,
        "verified":list(models.REQUIRED),"stores":["store_001"]}})
    replies.append(("inventory",{}))
    def post(path,key,body,role="operator"):
        result = client.post(path,headers={**tokens[role],"Idempotency-Key":key},json=body)
        assert result.is_success,result.text
        return result.json()
    t = post("/api/tasks","create",{"store_id":"store_001","mode":"authorized","skus":["P103"],
             "goal":"近7天库存补货","requested_actions":["investigate","create_draft","submit"]})
    path = "/api/tasks/"+t["task_id"]
    def detail():
        return client.get(path,headers=tokens["operator"]).json()
    assert worker.once(supervisor.execute)
    task=detail()
    assert task["state"]=="waiting_submit" and task["engine"]=="pi",task["result"]
    assert task["result"]["quote"]["items"]["P103"]["incoming"]==8
    post(path+"/grants","confirm",{"expected_version":task["version"],"action":"submit","currency":"CNY",
         "max_units_per_sku":1000,"max_amount_cents":10000000,"skus":["P103"],
         "expires_at":(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()})
    assert worker.once(supervisor.execute)
    t=detail()
    assert t["state"]=="waiting_approval",t["result"]
    p=t["result"]["plan"]
    post(path+"/plan","approve",{"expected_version":t["version"],"action":"approve",
        "version":p["version"],"plan":p["plan"]},"reviewer")
    assert worker.once(supervisor.execute)
    assert detail()["state"]=="completed" and len(requests)==1
    assert "fixture-only" not in str(detail())
