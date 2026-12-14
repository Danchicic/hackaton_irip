"""Journal of tool calls and evidence of a run."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from skillproof_agents.domain.tools import (
    Evidence,
    EvidenceKind,
    ToolCall,
    ToolCallStatus,
    ToolEffect,
)


class ToolJournal(ABC):
    @abstractmethod
    async def start_call(
        self, *, run_id: UUID, scope: str, tool: str, effect: ToolEffect, args: dict[str, Any]
    ) -> UUID: ...

    @abstractmethod
    async def finish_call(
        self,
        call_id: UUID,
        *,
        status: ToolCallStatus,
        result: dict[str, Any] | None,
        error: str | None,
        duration_ms: int,
    ) -> None: ...

    @abstractmethod
    async def add_evidence(
        self,
        *,
        run_id: UUID,
        tool_call_id: UUID | None,
        scope: str,
        kind: EvidenceKind,
        ref: str,
        excerpt: str,
    ) -> Evidence: ...

    @abstractmethod
    async def list_evidence(self, run_ids: Sequence[UUID]) -> list[Evidence]: ...

    @abstractmethod
    async def list_calls(self, run_id: UUID) -> list[ToolCall]: ...

    @abstractmethod
    async def reconcile_interrupted(self, run_id: UUID) -> list[ToolCall]:
        """Mark calls without completion: read -> failed, write -> unknown. Returns them."""
