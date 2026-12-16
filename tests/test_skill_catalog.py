import logging
import shutil

import pytest

from app.config import get_settings
from app.services import skill_catalog as skills


def test_lazy_and_pinned(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(skills, "ROOT", shutil.copytree(skills.ROOT, tmp_path / "skills"))
    caplog.set_level(logging.INFO)
    assert {item["role"] for item in skills.directory()} == set(skills.ACCESS)
    assert "skills.body" not in caplog.text
    pinned = skills.pin(["products", "inventory"])
    assert "skills.reference inventory_alert" in caplog.text
    assert "skills.reference product_rank" not in caplog.text
    assert "skills.body daily_report" not in caplog.text
    path = skills.ROOT / "inventory/inventory_alert/SKILL.md"
    path.write_text("write order", encoding="utf8")
    assert skills.pin(["inventory"])[0]["digest"] != pinned[-1]["digest"]
    assert "write order" not in pinned[-1]["text"]
    skills.allow(pinned[-1], "inventory", "inventory")
    for tool in ("write", "products", "delegate"):
        with pytest.raises(PermissionError):
            skills.allow(pinned[-1], "inventory", tool)
    monkeypatch.setattr(get_settings(), "disabled_tools", "inventory")
    with pytest.raises(PermissionError):
        skills.allow(pinned[-1], "inventory", "inventory")
