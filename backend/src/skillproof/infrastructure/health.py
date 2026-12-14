import asyncio

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from skillproof.application.interfaces.health import HealthChecker
from skillproof.infrastructure.storage.minio import MinioFileStorage


class InfraHealthChecker(HealthChecker):
    def __init__(self, engine: AsyncEngine, redis: Redis, storage: MinioFileStorage) -> None:
        self._engine = engine
        self._redis = redis
        self._storage = storage

    async def check(self) -> dict[str, str]:
        async def db() -> None:
            async with self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))

        async def redis() -> None:
            await self._redis.ping()

        checks = {"database": db(), "redis": redis(), "storage": self._storage.ping()}
        results = await asyncio.gather(
            *(asyncio.wait_for(c, timeout=3) for c in checks.values()), return_exceptions=True
        )
        return {
            name: "ok" if not isinstance(result, BaseException) else f"error: {type(result).__name__}"
            for name, result in zip(checks, results, strict=True)
        }
