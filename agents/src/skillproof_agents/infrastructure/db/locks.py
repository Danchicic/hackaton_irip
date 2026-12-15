"""PostgreSQL advisory lock per teacher; held on its own connection only for the read-modify-write step."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from skillproof_agents.application.interfaces.locks import ProfileLock


class PostgresProfileLock(ProfileLock):
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    def hold(self, teacher_id: str) -> AbstractAsyncContextManager[None]:
        return self._hold(teacher_id)

    @asynccontextmanager
    async def _hold(self, teacher_id: str) -> AsyncIterator[None]:
        key = f"teacher_profile:{teacher_id}"
        async with self._engine.connect() as conn:
            await conn.execute(text("SELECT pg_advisory_lock(hashtextextended(:k, 0))"), {"k": key})
            try:
                yield
            finally:
                await conn.execute(text("SELECT pg_advisory_unlock(hashtextextended(:k, 0))"), {"k": key})


class InProcessProfileLock(ProfileLock):
    """For tests and the single-process fake setup."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    def hold(self, teacher_id: str) -> AbstractAsyncContextManager[None]:
        return self._locks.setdefault(teacher_id, asyncio.Lock())
