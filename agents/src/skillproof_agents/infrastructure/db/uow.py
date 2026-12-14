from types import TracebackType
from typing import Self

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from skillproof_agents.application.interfaces.uow import UnitOfWork, UnitOfWorkFactory
from skillproof_agents.infrastructure.db.repositories import (
    SqlChatRepository,
    SqlDocumentCacheRepository,
    SqlEvidenceRepository,
    SqlMemoryRuleRepository,
    SqlRunRepository,
    SqlToolCallRepository,
)


class SqlUnitOfWork(UnitOfWork):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory
        self._session: AsyncSession | None = None

    async def __aenter__(self) -> Self:
        self._session = self._factory()
        self.runs = SqlRunRepository(self._session)
        self.chats = SqlChatRepository(self._session)
        self.tool_calls = SqlToolCallRepository(self._session)
        self.evidence = SqlEvidenceRepository(self._session)
        self.memory_rules = SqlMemoryRuleRepository(self._session)
        self.documents = SqlDocumentCacheRepository(self._session)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        assert self._session is not None
        if exc_type is not None:
            await self._session.rollback()
        await self._session.close()
        self._session = None

    async def commit(self) -> None:
        assert self._session is not None
        await self._session.commit()

    async def rollback(self) -> None:
        assert self._session is not None
        await self._session.rollback()


class SqlUnitOfWorkFactory(UnitOfWorkFactory):
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    def __call__(self) -> UnitOfWork:
        return SqlUnitOfWork(self._factory)
