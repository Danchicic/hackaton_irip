"""Live run events for SSE subscribers."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID


@dataclass(slots=True, frozen=True)
class RunEvent:
    seq: int
    event: str
    data: dict[str, Any]


class RunEventBus(ABC):
    @abstractmethod
    def open(self, run_id: UUID) -> None: ...

    @abstractmethod
    def is_open(self, run_id: UUID) -> bool: ...

    @abstractmethod
    def publish(self, run_id: UUID, event: str, data: dict[str, Any]) -> RunEvent: ...

    @abstractmethod
    def close(self, run_id: UUID) -> None: ...

    @abstractmethod
    def subscribe(self, run_id: UUID) -> AsyncIterator[RunEvent]:
        """Replays past events of the run, then yields live ones until close."""
