"""Read-only MCP server. Each process receives one authorized snapshot."""
import json
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

server = FastMCP("xingfan-supply")
snapshot = json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))


@server.tool(annotations=ToolAnnotations(readOnlyHint=True), structured_output=False)
def supply(store: str, version: str, skus: list[str]) -> str:
    """Read terms and purchase lines from the assigned store and version."""
    if store != snapshot["store"] or version != snapshot["version"] or not set(skus) <= set(snapshot["scope"]):
        raise ValueError("outside snapshot")
    return json.dumps({"store": store, "version": version,
                       "items": {k: snapshot["items"].get(k) for k in skus}}, ensure_ascii=False)


if __name__ == "__main__":
    server.run(transport="stdio")
