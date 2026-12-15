"""LangGraph checkpointer and Store in the service PostgreSQL (one psycopg driver for the whole service)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.store.postgres.aio import AsyncPostgresStore
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from skillproof_agents.infrastructure.db.session import plain_postgres_url


@asynccontextmanager
async def postgres_checkpointer(database_url: str, *, max_size: int = 10) -> AsyncIterator[AsyncPostgresSaver]:
    pool = AsyncConnectionPool(
        conninfo=plain_postgres_url(database_url),
        max_size=max_size,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
    await pool.open()
    try:
        # Tables are created by the Alembic migration that calls PostgresSaver.setup().
        yield AsyncPostgresSaver(pool)  # type: ignore[arg-type]
    finally:
        await pool.close()


@asynccontextmanager
async def postgres_store(database_url: str, *, max_size: int = 5) -> AsyncIterator[AsyncPostgresStore]:
    """Long-term teacher profile. Tables are created by the Alembic migration that calls PostgresStore.setup()."""
    pool = AsyncConnectionPool(
        conninfo=plain_postgres_url(database_url),
        max_size=max_size,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
    await pool.open()
    try:
        yield AsyncPostgresStore(pool)  # type: ignore[arg-type]
    finally:
        await pool.close()
