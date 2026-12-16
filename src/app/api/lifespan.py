import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, TypedDict

import duckdb
from fastapi import FastAPI
from loguru import logger

from app.config import get_settings
from app.services.accounts import initialize
from app.services.ecommerce_seed import init_ecommerce_sandbox


class AppState(TypedDict):
    db_pool: object | None
    duck_db_conn: duckdb.DuckDBPyConnection
    graph: Any
    prompt_store: Any
    query_store: Any
    connection_service: Any


_TABLE_DDL_KEYS = [
    "ddl.create_api_keys",
    "ddl.create_connections",
    "ddl.create_schema_catalog",
    "ddl.create_query_history",
    "ddl.create_usage_events",
    "ddl.create_indexes",
]


async def _initialize_tables(
    db_pool: object,
    query_store: Any,
) -> None:
    async with db_pool.connection() as conn:  # type: ignore[attr-defined]
        async with conn.transaction():
            for key in _TABLE_DDL_KEYS:
                try:
                    ddl = query_store.get_query(key)
                    await conn.execute(ddl)
                except KeyError:
                    logger.warning(
                        "DDL query {key} not found, skipping.",
                        key=key,
                    )
    logger.info("Application tables initialized")


@asynccontextmanager
async def lifespan(
    app: FastAPI,
) -> AsyncIterator[AppState]:
    settings = get_settings()
    if settings.full_dsn:
        from app.services.full import migrate
        migrate()
    initialize(settings.workbench_db)

    db_pool = None
    connection_service = None
    prompt_store = None
    query_store = None
    anthropic_client = None
    graph = None

    if settings.db is not None:
        try:
            from cryptography.fernet import Fernet
            from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

            from app.connectors import ConnectionService
            from app.db import QueryStore, create_db_connection_pool
            from app.tools import get_tool_handler
            from app.utils import PromptStore

            db_pool = create_db_connection_pool(settings=settings)
            await db_pool.open()

            cipher = Fernet(
                settings.fernet_key.encode()
                if settings.fernet_key
                else Fernet.generate_key()
            )
            connection_service = ConnectionService(db_pool=db_pool, cipher=cipher)
            prompt_store = PromptStore(prompts_dir=settings.paths.prompts_dir)
            query_store = QueryStore(base_query_path=settings.paths.queries_dir)
            await _initialize_tables(db_pool, query_store)
        except Exception as exc:
            logger.warning(
                "PostgreSQL unavailable ({err}), falling back to embedded DuckDB mode.",
                err=exc,
            )
            db_pool = None
    else:
        logger.info("Running in zero-dependency DuckDB sandbox mode.")

    duck_db_conn = init_ecommerce_sandbox(db_path=settings.duckdb_path)
    logger.info("DuckDB e-commerce sandbox ready ({path})", path=settings.duckdb_path)

    if db_pool is not None and os.getenv("ANTHROPIC_API_KEY", "").strip():
        from anthropic import AsyncAnthropic
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        from app.graphs import create_chat_graph
        from app.tools import get_tool_handler

        anthropic_client = AsyncAnthropic()
        tool_handler = get_tool_handler(
            dependencies={
                "conn": duck_db_conn,
                "connection_service": connection_service,
            }
        )
        graph = create_chat_graph(
            anthropic_client=anthropic_client,
            tool_handler=tool_handler,
            prompt_store=prompt_store,
            checkpointer=AsyncPostgresSaver(conn=db_pool),  # type: ignore
        )

    yield {
        "db_pool": db_pool,
        "duck_db_conn": duck_db_conn,
        "graph": graph,
        "prompt_store": prompt_store,
        "query_store": query_store,
        "connection_service": connection_service,
    }

    logger.info("Shutting down services")
    if db_pool is not None:
        await db_pool.close()
    duck_db_conn.close()
    if anthropic_client is not None:
        await anthropic_client.close()
    logger.info("Shutdown complete")
