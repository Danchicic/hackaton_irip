import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession


class SqlRepository[T]:
    entity: type[T]

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, entity_id: uuid.UUID) -> T | None:
        return await self._session.get(self.entity, entity_id)

    def add(self, entity: T) -> None:
        self._session.add(entity)

    async def delete(self, entity: T) -> None:
        await self._session.delete(entity)

    def _select(self) -> Select[tuple[T]]:
        return select(self.entity)

    async def _one(self, stmt: Select[Any]) -> T | None:
        return (await self._session.scalars(stmt.limit(1))).first()

    async def _all(self, stmt: Select[Any]) -> Sequence[T]:
        return (await self._session.scalars(stmt)).all()
