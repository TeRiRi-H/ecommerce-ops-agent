import asyncio
from types import SimpleNamespace

import pytest

from app.services.tools import erp


def test_actual_mcp(monkeypatch):
    source = erp.sandbox("store_001","2026-12-16")
    items = asyncio.run(erp.query(source, ["P103"]))
    line = items["P103"]["lines"][0]
    assert line["ordered"]-line["received"]-line["cancelled"] == 8
    for name, schema in [("write",erp.SCHEMA), ("supply",{})]:
        with pytest.raises(ValueError):
            erp.verify([SimpleNamespace(name=name, inputSchema=schema)])
    with pytest.raises(ValueError):
        erp.read(source, ["P201"])
    monkeypatch.setattr(erp.get_settings(), "disabled_tools", "supply")
    with pytest.raises(ConnectionError, match="2026-12-16.*P103"):
        erp.read(source, ["P103"])
