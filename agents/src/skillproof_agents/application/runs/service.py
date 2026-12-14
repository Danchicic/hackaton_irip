"""Creating runs idempotently and reading their state (GET /runs/{id})."""

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid4

from skillproof_agents.application.interfaces.clock import Clock
from skillproof_agents.application.interfaces.uow import UnitOfWork, UnitOfWorkFactory
from skillproof_agents.domain.errors import ConflictError, DuplicateRunError, NotFoundError
from skillproof_agents.domain.runs import AgentName, AgentRun, RunOperation, RunStatus

OnCreate = Callable[[UnitOfWork, AgentRun], Awaitable[None]]


class RunService:
    def __init__(self, uow_factory: UnitOfWorkFactory, clock: Clock) -> None:
        self._uow = uow_factory
        self._clock = clock

    async def create(
        self,
        *,
        agent: AgentName,
        operation: RunOperation,
        idempotency_key: str,
        input: dict[str, Any],
        session_id: UUID | None = None,
        status: RunStatus = RunStatus.QUEUED,
        context: dict[str, Any] | None = None,
        on_create: OnCreate | None = None,
    ) -> tuple[AgentRun, bool]:
        """Returns (run, created). Repeating the key returns the existing run."""
        async with self._uow() as uow:
            existing = await uow.runs.get_by_key(agent, idempotency_key)
        if existing is not None:
            return self._check_same(existing, operation, session_id), False
        now = self._clock.now()
        run = AgentRun(
            id=uuid4(),
            agent=agent,
            operation=operation,
            idempotency_key=idempotency_key,
            status=status,
            input=input,
            created_at=now,
            session_id=session_id,
            started_at=now if status is RunStatus.RUNNING else None,
            context=context or {},
        )
        try:
            async with self._uow() as uow:
                await uow.runs.add(run)
                if on_create is not None:
                    await on_create(uow, run)
                await uow.commit()
        except DuplicateRunError:
            # Concurrent request with the same key won the race.
            async with self._uow() as uow:
                existing = await uow.runs.get_by_key(agent, idempotency_key)
            if existing is None:
                raise
            return self._check_same(existing, operation, session_id), False
        return run, True

    @staticmethod
    def _check_same(run: AgentRun, operation: RunOperation, session_id: UUID | None) -> AgentRun:
        if run.operation is not operation or run.session_id != session_id:
            raise ConflictError("Idempotency-Key уже использован для другой операции", code="idempotency_key.reused")
        return run

    async def get(self, run_id: UUID) -> AgentRun:
        async with self._uow() as uow:
            run = await uow.runs.get(run_id)
        if run is None:
            raise NotFoundError("Запуск не найден", code="run.not_found")
        return run

    async def view(self, run_id: UUID) -> dict[str, Any]:
        run = await self.get(run_id)
        result: dict[str, Any] | None = run.result
        if run.operation in (
            RunOperation.ASSIGNMENT_MESSAGE,
            RunOperation.ASSIGNMENT_QUESTIONS,
            RunOperation.SUBMISSION_MESSAGE,
        ):
            async with self._uow() as uow:
                message = await uow.chats.get_message_by_run(run.id)
            result = {"message": message.to_public()} if message is not None else None
        return {
            "run_id": str(run.id),
            "agent": run.agent.value,
            "operation": run.operation.value,
            "status": run.status.value,
            "session_id": str(run.session_id) if run.session_id else None,
            "created_at": run.created_at.isoformat(),
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            "partial_reason": run.partial_reason,
            "error": {"code": run.error.code, "message": run.error.message} if run.error else None,
            "result": result if run.status.is_terminal else None,
        }
