"""Chat sessions of AssignmentAgent and AssistantAgent."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

from skillproof_agents.application.chats.runner import ChatRequest, ChatRunner
from skillproof_agents.application.dto import (
    AssignmentMessageRequest,
    AssignmentQuestionsRequest,
    CreateAssignmentChat,
    CreateSubmissionChat,
    SubmissionMessageRequest,
    dump_request,
)
from skillproof_agents.application.interfaces.clock import Clock
from skillproof_agents.application.interfaces.events import RunEventBus
from skillproof_agents.application.interfaces.uow import UnitOfWork, UnitOfWorkFactory
from skillproof_agents.application.runs.service import RunService
from skillproof_agents.domain.chat import ChatKind, ChatMessage, ChatRole, ChatSession
from skillproof_agents.domain.errors import InvalidInputError, NotFoundError
from skillproof_agents.domain.runs import AgentName, AgentRun, RunOperation, RunStatus

POLL_INTERVAL_S = 0.5


class ChatService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        runs: RunService,
        runner: ChatRunner,
        bus: RunEventBus,
        clock: Clock,
    ) -> None:
        self._uow = uow_factory
        self._runs = runs
        self._runner = runner
        self._bus = bus
        self._clock = clock

    async def create_assignment_session(self, data: CreateAssignmentChat) -> ChatSession:
        session = ChatSession(
            id=uuid4(),
            kind=ChatKind.ASSIGNMENT,
            created_at=self._clock.now(),
            teacher_id=data.teacher_id,
            discipline_id=data.discipline_id,
            assignment_version_ref=data.assignment_version_ref,
        )
        async with self._uow() as uow:
            await uow.chats.add_session(session)
            await uow.commit()
        return session

    async def create_submission_session(self, data: CreateSubmissionChat) -> ChatSession:
        async with self._uow() as uow:
            if data.review_run_id is not None:
                review = await uow.runs.get(data.review_run_id)
                if review is None or review.operation is not RunOperation.REVIEW:
                    raise NotFoundError("Проверка не найдена", code="run.not_found")
            session = ChatSession(
                id=uuid4(),
                kind=ChatKind.SUBMISSION,
                created_at=self._clock.now(),
                attempt_id=data.attempt_id,
                review_run_id=data.review_run_id,
            )
            await uow.chats.add_session(session)
            await uow.commit()
        return session

    async def session(self, session_id: UUID, kind: ChatKind) -> ChatSession:
        async with self._uow() as uow:
            session = await uow.chats.get_session(session_id)
        if session is None or session.kind is not kind:
            raise NotFoundError("Сессия чата не найдена", code="chat.not_found")
        return session

    async def history(self, session_id: UUID, kind: ChatKind) -> list[dict[str, Any]]:
        await self.session(session_id, kind)
        async with self._uow() as uow:
            messages = await uow.chats.list_messages(session_id)
        return [m.to_public() for m in messages]

    async def start(self, session_id: UUID, kind: ChatKind, idempotency_key: str, request: ChatRequest) -> AgentRun:
        session = await self.session(session_id, kind)
        if isinstance(request, SubmissionMessageRequest):
            agent, operation = AgentName.ASSISTANT, RunOperation.SUBMISSION_MESSAGE
            if request.submission_format == "file" and request.document is None:
                raise InvalidInputError("Для файловой сдачи нужен document", code="document.required")
        elif isinstance(request, AssignmentQuestionsRequest):
            agent, operation = AgentName.ASSIGNMENT, RunOperation.ASSIGNMENT_QUESTIONS
        else:
            agent, operation = AgentName.ASSIGNMENT, RunOperation.ASSIGNMENT_MESSAGE
        teacher_message_id = uuid4()
        teacher_text = (
            request.text
            if isinstance(request, (AssignmentMessageRequest, SubmissionMessageRequest))
            else f"Сгенерировать ещё: {'открытые' if request.kind == 'open' else 'закрытые'} вопросы, {request.count}"
        )

        async def add_teacher_message(uow: UnitOfWork, run: AgentRun) -> None:
            await uow.chats.add_message(
                ChatMessage(
                    id=teacher_message_id,
                    session_id=session.id,
                    role=ChatRole.TEACHER,
                    text=teacher_text or "",
                    created_at=self._clock.now(),
                    run_id=run.id,
                )
            )

        run, created = await self._runs.create(
            agent=agent,
            operation=operation,
            idempotency_key=idempotency_key,
            # Chat runs execute in-process: tokens stay in memory and are not stored.
            input=dump_request(request, reveal_secrets=False),
            session_id=session.id,
            status=RunStatus.RUNNING,
            context={"teacher_message_id": str(teacher_message_id)},
            on_create=add_teacher_message,
        )
        if created:
            self._runner.launch(run, session, request)
        return run

    async def events(self, run: AgentRun) -> AsyncIterator[dict[str, Any]]:
        """Live stream if the run is executing here, otherwise replay of the stored events."""
        if self._bus.is_open(run.id):
            async for event in self._bus.subscribe(run.id):
                yield {"event": event.event, "data": event.data, "id": str(event.seq)}
            return
        current = run
        while not current.status.is_terminal:
            await asyncio.sleep(POLL_INTERVAL_S)
            current = await self._runs.get(run.id)
        for index, stored in enumerate(current.events or _synthetic_events(current)):
            yield {"event": stored["event"], "data": stored["data"], "id": str(index)}


def _synthetic_events(run: AgentRun) -> list[dict[str, Any]]:
    base = {"run_id": str(run.id)}
    events: list[dict[str, Any]] = [{"event": "run_started", "data": base}]
    if run.error is not None:
        events.append({"event": "error", "data": {**base, "code": run.error.code, "message": run.error.message}})
    events.append(
        {"event": "run_finished", "data": {**base, "status": run.status.value, "partial_reason": run.partial_reason}}
    )
    return events
