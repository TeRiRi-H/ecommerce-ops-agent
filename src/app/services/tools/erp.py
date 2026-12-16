"""The tool gateway grants one read, scoped to specific SKUs and an immutable batch."""
import asyncio
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from app.config import get_settings
from app.services.ecommerce_seed import _STORE_PRODUCTS

SERVER = Path(__file__).resolve().parents[4] / "erp-mcp/server.py"
SCHEMA = {
    "type": "object", "title": "supplyArguments",
    "properties": {"store": {"type":"string","title":"Store"},
                   "version": {"type":"string","title":"Version"},
                   "skus": {"type":"array","items":{"type":"string"},"title":"Skus"}},
    "required": ["store","version","skus"],
}


def sandbox(store, as_of):
    day = date.fromisoformat(as_of)
    items = {}
    for sku, *_ in _STORE_PRODUCTS[store]:
        lines = []
        if sku == "P103":
            lines.append({"order":"PO-103", "line":"1", "ordered":16, "received":5, "cancelled":3,
                          "eta":(day+timedelta(days=3)).isoformat(), "status":"confirmed"})
        items[sku] = {"supplier":"SIM-"+sku, "pack":12, "minimum":12, "lead":5,
                      "price":5000, "currency":"CNY", "unit":"件", "effective":as_of,
                      "until":(day+timedelta(days=7)).isoformat(), "complete":True, "lines":lines}
    return {"store":store, "source":"sandbox", "version":"sandbox-1-"+as_of,
            "as_of":as_of, "items":items}


def verify(tools):
    if len(tools) != 1 or tools[0].name != "supply" or tools[0].inputSchema != SCHEMA:
        raise ValueError("ERP 工具契约已变更")
    if not tools[0].annotations or tools[0].annotations.readOnlyHint is not True:
        raise ValueError("ERP 工具未声明只读")


async def query(source, skus):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    if "supply" in get_settings().disabled_tools.split(",") or not SERVER.is_file():
        raise ValueError("ERP 已停用")
    with TemporaryDirectory() as folder:
        path = Path(folder) / "snapshot.json"
        path.write_text(json.dumps({**source, "scope": skus,
                                    "items": {k:source["items"].get(k) for k in skus}}), encoding="utf8")
        params = StdioServerParameters(command=sys.executable, args=[str(SERVER), str(path)], cwd=folder)
        async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as session:
            await session.initialize()
            await session.send_ping()
            verify((await session.list_tools()).tools)
            scope = {k:source[k] for k in ("store","version")}
            response = await session.call_tool("supply", {**scope, "skus":skus})
            if response.isError or len(response.content) != 1:
                raise ValueError("ERP 响应异常")
            result = json.loads(response.content[0].text)
            if result != {**scope, "items":{k:source["items"].get(k) for k in skus}}:
                raise ValueError("采购快照与请求不一致")
            return result["items"]


def read(source, skus):
    if not skus:
        return {}
    known = {r[0] for r in _STORE_PRODUCTS[source["store"]]}
    if not set(skus) <= known:
        raise ValueError("商品范围错误")
    try:
        return asyncio.run(asyncio.wait_for(query(source, skus), timeout=25))
    except Exception:
        raise ConnectionError(f"ERP 不可用，缺少采购条款、报价和在途。数据截止 {source['as_of']}，"
                              f"影响商品 {'、'.join(skus)}") from None
