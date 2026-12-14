"""Unit of Work: one transaction per business operation."""

from abc import ABC, abstractmethod
from types import TracebackType
from typing import Self

from skillproof_agents.application.interfaces.repositories import (
    ChatRepository,
    DocumentCacheRepository,
    EvidenceRepository,
    MemoryRuleRepository,
    RunRepository,
    ToolCallRepository,
)


class UnitOfWork(ABC):
    runs: RunRepository
    chats: ChatRepository
    tool_calls: ToolCallRepository
    evidence: EvidenceRepository
    memory_rules: MemoryRuleRepository
    documents: DocumentCacheRepository

    @abstractmethod
    async def __aenter__(self) -> Self: ...

    @abstractmethod
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    @abstractmethod
    async def commit(self) -> None: ...

    @abstractmethod
    async def rollback(self) -> None: ...


class UnitOfWorkFactory(ABC):
    @abstractmethod
    def __call__(self) -> UnitOfWork: ...
