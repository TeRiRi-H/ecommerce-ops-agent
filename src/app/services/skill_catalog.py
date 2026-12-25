"""Business text is data. Only the application can authorize a tool."""
import hashlib
import json
import logging
from pathlib import Path

from app.config import get_settings
from app.services.skills_registry import get_skill_by_id

ROOT = Path(__file__).with_name("skills")
LOG = logging.getLogger(__name__)
ACCESS = {
    "supervisor": {"daily", "sales", "channels", "members", "diagnose", "products", "inventory"},
    "analytics": {"sales", "channels", "members", "diagnose"},
    "product": {"products"},
    "inventory": {"inventory"},
}


def index():
    directory = json.loads((ROOT / "index.json").read_text(encoding="utf8"))
    LOG.info("skills.index count=%d", len(directory))
    return directory


def load(skill_id, *, reference=False, override_text=None):
    entry = index()[skill_id]
    folder = ROOT / entry["role"] / skill_id
    text = override_text if override_text is not None else (folder / "SKILL.md").read_text(encoding="utf8")
    LOG.info("skills.body %s", skill_id)
    if reference and override_text is None:
        text += "\n" + (folder / "reference.md").read_text(encoding="utf8")
        LOG.info("skills.reference %s", skill_id)
    digest = hashlib.sha256((json.dumps(entry, sort_keys=True) + text).encode()).hexdigest()
    return {**entry, "id": skill_id, "digest": digest, "text": text}


def pin(topics, overrides=None):
    entries = index()
    ids = ["investigation"] if len(topics) > 1 else []
    for name in topics:
        match = next(k for k, item in entries.items() if name in item["tools"])
        if match not in ids:
            ids.append(match)
    overrides = overrides or {}
    return [
        load(k, reference=k in {"inventory_alert", "gmv_attribution"}, override_text=overrides.get(k))
        for k in ids
    ]


def allow(skill, role, tool, *, direct=False):
    current = index().get(skill["id"])
    disabled = get_settings().disabled_tools.split(",")
    if (not current or current["role"] != skill["role"]
            or (role != skill["role"] and not (direct and role == "supervisor"))
            or tool not in skill["tools"] or tool not in current["tools"]
            or tool not in ACCESS.get(role, ()) or tool in disabled):
        raise PermissionError("技能或工具已禁用")


def directory():
    for sid, item in index().items():
        legacy = get_skill_by_id(sid)
        yield {"id": sid, **item, "name": legacy.name if legacy else item["name"]}
