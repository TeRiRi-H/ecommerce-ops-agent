"""Optional Advanced observability endpoints (metrics disabled/safe when unused)."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from app.modules.advanced.observability import AdvancedObservability

router = APIRouter(prefix="/advanced", tags=["advanced"])
_OBS = AdvancedObservability()


@router.get("/metrics", response_class=PlainTextResponse)
def metrics():
    return _OBS.render_prometheus()


@router.get("/status")
def status():
    return {
        "prometheus_enabled": _OBS.prometheus_enabled,
        "loki_enabled": _OBS.loki_enabled,
        "langfuse_enabled": _OBS.langfuse_enabled,
        "elasticsearch_required": False,
    }
