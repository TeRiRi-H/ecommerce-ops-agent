from app.infrastructure import telemetry
from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.lifespan import lifespan
from app.api.rate_limit import RateLimitMiddleware
from app.api.routers.advanced import router as advanced_router
from app.api.routers.campaigns import router as campaigns_router
from app.api.routers.crm import router as crm_router
from app.api.routers.evaluation import router as evaluation_router
from app.api.routers.improvement import router as improvement_router
from app.api.routers.knowledge import router as knowledge_router
from app.api.routers.lab import router as lab_router
from app.api.routers.multi_agent import router as multi_agent_router
from app.api.routers.supply import router as supply_router
from app.api.routers.tasks import router as tasks_router
from app.api.routers.plans import router as plans_router
from app.api.routers.workbench import router as workbench_router
from app.api.routers.workflows import router as workflows_router
from app.config import get_settings

settings = get_settings()

app = FastAPI(
    title="星帆 · 电商经营 Agent & Text2SQL 工作台",
    lifespan=lifespan,
    docs_url="/docs" if not settings.is_production else None,
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.parsed_cors_origins,
    allow_credentials="*" not in settings.parsed_cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)
app.add_middleware(
    RateLimitMiddleware,  # type: ignore
    requests_per_minute=settings.rate_limit_rpm,
)

app.add_middleware(telemetry.TraceMiddleware)

# Workbench API (/api/*) - zero-dependency e-commerce sandbox & Eval endpoints
app.include_router(router=advanced_router, prefix="/api")
app.include_router(router=campaigns_router, prefix="/api")
app.include_router(router=crm_router, prefix="/api")
app.include_router(router=evaluation_router, prefix="/api")
app.include_router(router=improvement_router, prefix="/api")
app.include_router(router=knowledge_router, prefix="/api")
app.include_router(router=lab_router, prefix="/api")
app.include_router(router=multi_agent_router, prefix="/api")
app.include_router(router=supply_router, prefix="/api")
app.include_router(router=tasks_router, prefix="/api")
app.include_router(router=plans_router, prefix="/api")
app.include_router(router=workbench_router, prefix="/api")
app.include_router(router=workflows_router, prefix="/api")


@app.get("/v1/api/health/liveness", tags=["health"])
async def check_liveness_compat() -> dict[str, str]:
    return {"status": "ok"}


if settings.db is not None:
    from app.api.routers import (
        catalog_router,
        chat_router,
        connections_router,
        data_router,
        health_router,
        history_router,
        keys_router,
        usage_router,
    )

    api_router = APIRouter(prefix="/v1/api")
    api_router.include_router(router=health_router, prefix="/health")
    api_router.include_router(router=keys_router)
    api_router.include_router(router=chat_router)
    api_router.include_router(router=data_router, prefix="/data")
    api_router.include_router(router=connections_router)
    api_router.include_router(router=catalog_router)
    api_router.include_router(router=history_router)
    api_router.include_router(router=usage_router)
    app.include_router(router=api_router)
