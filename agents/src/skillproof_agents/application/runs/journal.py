"""ToolJournal over the Unit of Work: each record is its own short transaction."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

from skillproof_agents.application.interfaces.clock import Clock
from skillproof_agents.application.interfaces.journal import ToolJournal
from skillproof_agents.application.interfaces.uow import UnitOfWorkFactory
from skillproof_agents.domain.tools import (
    Evidence,
    EvidenceKind,
    ToolCall,
    ToolCallStatus,
    ToolEffect,
)


class UowToolJournal(ToolJournal):
    def __init__(self, uow_factory: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow = uow_factory
        self._clock = clock

    async def start_call(
        self, *, run_id: UUID, scope: str, tool: str, effect: ToolEffect, args: dict[str, Any]
    ) -> UUID:
        call = ToolCall(
            id=uuid4(),
            run_id=run_id,
            scope=scope,
            tool=tool,
            effect=effect,
            args=args,
            status=ToolCallStatus.STARTED,
            started_at=self._clock.now(),
        )
        async with self._uow() as uow:
            await uow.tool_calls.add(call)
            await uow.commit()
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
        async with self._uow() as uow:
            await uow.tool_calls.finish(
                call_id,
                status=status,
                result=result,
                error=error,
                finished_at=self._clock.now(),
                duration_ms=duration_ms,
            )
            await uow.commit()

    async def add_evidence(
        self,
        *,
        run_id: UUID,
        tool_call_id: UUID | None,
        scope: str,
        kind: EvidenceKind,
        ref: str,
        excerpt: str,
    ) -> Evidence:
        evidence = Evidence(
            id=uuid4(),
            run_id=run_id,
            kind=kind,
            ref=ref,
            excerpt=excerpt,
            scope=scope,
            tool_call_id=tool_call_id,
        )
        async with self._uow() as uow:
            await uow.evidence.add(evidence)
            await uow.commit()
        return evidence

    async def list_evidence(self, run_ids: Sequence[UUID]) -> list[Evidence]:
        async with self._uow() as uow:
            return list(await uow.evidence.list_for_runs(run_ids))

    async def list_calls(self, run_id: UUID) -> list[ToolCall]:
        async with self._uow() as uow:
            return list(await uow.tool_calls.list_for_run(run_id))

    async def reconcile_interrupted(self, run_id: UUID) -> list[ToolCall]:
        changed: list[ToolCall] = []
        async with self._uow() as uow:
            for call in await uow.tool_calls.list_for_run(run_id):
                if call.status is not ToolCallStatus.STARTED:
                    continue
                if call.effect is ToolEffect.READ:
                    # Read-only calls are safe to repeat: the resumed node calls them again.
                    call.status = ToolCallStatus.FAILED
                    await uow.tool_calls.set_status(call.id, call.status, "interrupted, will be repeated")
                else:
                    call.status = ToolCallStatus.UNKNOWN
                    await uow.tool_calls.set_status(call.id, call.status, "interrupted, outcome unknown")
                changed.append(call)
            await uow.commit()
        return changed
