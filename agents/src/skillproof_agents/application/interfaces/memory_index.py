"""Vector index of teacher memory rules."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from uuid import UUID

from skillproof_agents.domain.memory import MemoryRule


@dataclass(slots=True)
class MemoryHit:
    rule_id: UUID
    version: int
    score: float


class MemoryIndexUnavailableError(Exception):
    pass


class MemoryIndex(ABC):
    """Implementations always filter by teacher and discipline themselves."""

    @abstractmethod
    async def ensure_collection(self) -> None: ...

    @abstractmethod
    async def upsert(self, rule: MemoryRule, vector: list[float]) -> None: ...

    @abstractmethod
    async def delete(self, rule_id: UUID) -> None: ...

    @abstractmethod
    async def search(
        self, *, teacher_id: str, discipline_id: str, vector: list[float], limit: int
    ) -> list[MemoryHit]: ...

    @abstractmethod
    async def recreate(self) -> None: ...

    @abstractmethod
    async def health(self) -> bool: ...
