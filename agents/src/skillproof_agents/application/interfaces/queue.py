"""Queue of background runs stored in PostgreSQL."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from uuid import UUID

from skillproof_agents.domain.runs import AgentRun


@dataclass(slots=True)
class ClaimedRun:
    run: AgentRun
    recovered: bool


class RunQueue(ABC):
    @abstractmethod
    async def claim(self, *, worker_id: str, lease_s: int) -> ClaimedRun | None:
        """Atomically reserve one queued run or a running run with an expired lease."""

    @abstractmethod
    async def extend(self, run_id: UUID, *, worker_id: str, lease_s: int) -> bool: ...
