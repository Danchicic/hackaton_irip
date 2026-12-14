"""In-memory ToolJournal for graph unit tests."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from skillproof_agents.application.interfaces.journal import ToolJournal
from skillproof_agents.domain.tools import Evidence, EvidenceKind, ToolCall, ToolCallStatus, ToolEffect


class InMemoryToolJournal(ToolJournal):
    def __init__(self) -> None:
        self.calls: dict[UUID, ToolCall] = {}
        self.evidence: list[Evidence] = []

    async def start_call(
        self, *, run_id: UUID, scope: str, tool: str, effect: ToolEffect, args: dict[str, Any]
    ) -> UUID:
        call = ToolCall(uuid4(), run_id, scope, tool, effect, args, ToolCallStatus.STARTED, datetime.now(UTC))
        self.calls[call.id] = call
        return call.id

    async def finish_call(
        self,
        call_id: UUID,
        *,
        status: ToolCallStatus,
        result: dict[str, Any] | None,
        error: str | None,
        duration_ms: int,
    ) -> None:
        call = self.calls[call_id]
        call.status, call.result, call.error, call.duration_ms = status, result, error, duration_ms

    async def add_evidence(
        self, *, run_id: UUID, tool_call_id: UUID | None, scope: str, kind: EvidenceKind, ref: str, excerpt: str
    ) -> Evidence:
        evidence = Evidence(uuid4(), run_id, kind, ref, excerpt, scope, tool_call_id)
        self.evidence.append(evidence)
        return evidence

    async def list_evidence(self, run_ids: Sequence[UUID]) -> list[Evidence]:
        return [e for e in self.evidence if e.run_id in run_ids]

    async def list_calls(self, run_id: UUID) -> list[ToolCall]:
        return [c for c in self.calls.values() if c.run_id == run_id]

    async def reconcile_interrupted(self, run_id: UUID) -> list[ToolCall]:
        changed = []
        for call in self.calls.values():
            if call.run_id == run_id and call.status is ToolCallStatus.STARTED:
                call.status = ToolCallStatus.FAILED if call.effect is ToolEffect.READ else ToolCallStatus.UNKNOWN
                changed.append(call)
        return changed
