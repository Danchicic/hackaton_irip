"""Task ``process_agent_request``: send the request, read SSE, translate it to ``chat:{id}`` (section 6)."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from typing import Any

import structlog

from skillproof.application.agents.sessions import open_session
from skillproof.application.assignments.draft_ops import apply_assignment_draft, snapshot
from skillproof.application.dto.agents import (
    AgentEvent,
    AssignmentChatInput,
    QuestionsGenerateInput,
    SandboxAccess,
    SubmissionChatInput,
)
from skillproof.application.files.service import FileService
from skillproof.application.interfaces.agents import AgentClient, AgentSessionNotFoundError
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.events import EventPublisher, chat_channel
from skillproof.application.interfaces.security import TokenService
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.pipeline.runner import PipelineService
from skillproof.application.submissions.common import notify_submission
from skillproof.config import Settings
from skillproof.domain.assignments.entities import CheckScenario, VersionStatus
from skillproof.domain.reviews.entities import AgentChat, AgentRequest, AgentRequestKind, RunStatus

logger = structlog.get_logger()

STREAM_RETRIES = 2
RESULT_POLL_ATTEMPTS = 20
RESULT_POLL_INTERVAL_S = 3.0

SIMPLE_EVENTS = {
    "step": "run.step",
    "message_delta": "message.delta",
    "message_completed": "message.completed",
}


class AgentRequestProcessor:
    def __init__(
        self,
        uow: UnitOfWork,
        agents: AgentClient,
        events: EventPublisher,
        files: FileService,
        pipeline: PipelineService,
        tokens: TokenService,
        clock: Clock,
        settings: Settings,
    ) -> None:
        self._uow = uow
        self._agents = agents
        self._events = events
        self._files = files
        self._pipeline = pipeline
        self._tokens = tokens
        self._clock = clock
        self._settings = settings

    async def process(self, request_id: uuid.UUID) -> None:
        request = await self._uow.agent_requests.get(request_id)
        if request is None or request.status is not RunStatus.QUEUED:
            return
        structlog.contextvars.bind_contextvars(agent_request_id=str(request.id), kind=request.kind.value)
        if request.kind is AgentRequestKind.INDIVIDUAL_QUESTIONS:
            await self._individual_questions(request)
            return
        chat = await self._uow.agent_chats.get(request.chat_id) if request.chat_id else None
        if chat is None or chat.agent_session_id is None:
            request.status, request.error = RunStatus.FAILED, "chat_not_found"
            await self._uow.commit()
            return
        request.status = RunStatus.RUNNING
        await self._uow.commit()
        try:
            factory = await self._stream_factory(request, chat)
        except Exception as exc:  # noqa: BLE001
            logger.warning("agent_request_prepare_failed", error_type=type(exc).__name__)
            await self._fail(request, chat, "prepare_failed", "Не удалось подготовить запрос к агенту")
            return
        if factory is None:
            return
        await self._consume(request, chat, factory)

    # --- streaming -------------------------------------------------------------------------------

    async def _consume(
        self, request: AgentRequest, chat: AgentChat, factory: Callable[[], AsyncIterator[AgentEvent]]
    ) -> None:
        finished = False
        session_recreated = False
        for attempt in range(STREAM_RETRIES + 1):
            try:
                async for event in factory():
                    finished = await self._handle(request, chat, event) or finished
                if finished:
                    return
                break
            except AgentSessionNotFoundError:
                if request.agent_run_id is not None or session_recreated:
                    await self._fail(request, chat, "agent_session_not_found", "Сессия чата у агента не найдена")
                    return
                # Demo chats made by the fake client or a reset agents DB: open a new session and resend.
                try:
                    await open_session(self._uow, self._agents, chat)
                    await self._uow.commit()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("agent_session_recreate_failed", error_type=type(exc).__name__)
                    await self._fail(request, chat, "agent_unavailable", "Агентный сервис недоступен")
                    return
                session_recreated = True
                continue
            except Exception as exc:  # noqa: BLE001 - SSE broke; see section 8 for the recovery rules
                logger.warning("agent_stream_broken", attempt=attempt, error_type=type(exc).__name__)
                if request.agent_run_id is not None:
                    break
                await asyncio.sleep(1 + attempt)
        if finished:
            return
        if request.agent_run_id is None:
            await self._fail(request, chat, "agent_unavailable", "Агентный сервис недоступен")
            return
        for _ in range(RESULT_POLL_ATTEMPTS):
            try:
                state = await self._agents.get_run(request.agent_run_id)
            except Exception:  # noqa: BLE001
                state = None
            if state is not None and state.status.is_terminal:
                await self._finish(request, chat, state.status, state.partial_reason)
                return
            await asyncio.sleep(RESULT_POLL_INTERVAL_S)
        await self._fail(request, chat, "agent_timeout", "Агент не ответил")

    async def _handle(self, request: AgentRequest, chat: AgentChat, event: AgentEvent) -> bool:
        data = dict(event.data)
        if event.type == "run_started":
            request.agent_run_id = str(data.get("run_id") or "")
            await self._uow.commit()
            await self._publish(request, chat, "run.started", {"run_id": request.agent_run_id})
        elif event.type in SIMPLE_EVENTS:
            await self._publish(request, chat, SIMPLE_EVENTS[event.type], data)
        elif event.type == "draft":
            await self._draft(request, chat, data)
        elif event.type == "error":
            request.error = str(data.get("message") or data.get("code") or "error")
            await self._uow.commit()
            await self._publish(request, chat, "run.failed", {"code": data.get("code"), "message": data.get("message")})
        elif event.type == "run_finished":
            try:
                status = RunStatus(str(data.get("status")))
            except ValueError:
                status = RunStatus.FAILED
            await self._finish(request, chat, status, data.get("partial_reason"))
            return True
        return False

    async def _draft(self, request: AgentRequest, chat: AgentChat, data: dict[str, Any]) -> None:
        kind = data.get("kind")
        if kind == "assignment" and chat.assignment_version_id is not None:
            version = await self._uow.versions.get(chat.assignment_version_id)
            if version is None or version.status is not VersionStatus.DRAFT:
                await self._publish(
                    request,
                    chat,
                    "draft.updated",
                    {"requirement_ids": [], "question_ids": [], "conflicts": [{"reason": "draft_not_found"}]},
                )
                return
            assert request.created_at is not None
            result = await apply_assignment_draft(self._uow, version, data, request.created_at)
            await self._uow.commit()
            await self._publish(
                request,
                chat,
                "draft.updated",
                {
                    "requirement_ids": [str(i) for i in result.requirement_ids],
                    "question_ids": [str(i) for i in result.question_ids],
                    "conflicts": result.conflicts,
                },
            )
        elif kind == "scenario" and chat.attempt_id is not None:
            attempt = await self._uow.attempts.get(chat.attempt_id)
            nested = data.get("scenario")
            raw: dict[str, Any] = nested if isinstance(nested, dict) else data
            if attempt is None or not raw.get("title"):
                return
            steps = raw.get("steps")
            scenario = CheckScenario(
                version_id=attempt.assignment_version_id,
                title=str(raw.get("title")),
                conditions=str(raw.get("conditions") or ""),
                steps=[str(s) for s in steps] if isinstance(steps, list) else [str(steps or "")],
                expected=str(raw.get("expected") or ""),
                evidence_ids=[str(e) for e in raw.get("evidence_ids") or []],
                source_chat_id=chat.id,
            )
            self._uow.scenarios.add(scenario)
            await self._uow.commit()
            await self._publish(request, chat, "scenario.drafted", {"scenario_id": str(scenario.id)})

    async def _finish(self, request: AgentRequest, chat: AgentChat, status: RunStatus, partial_reason: Any) -> None:
        request.status = status
        await self._uow.commit()
        logger.info("agent_request_finished", status=status.value)
        await self._publish(request, chat, "run.finished", {"status": status.value, "partial_reason": partial_reason})

    async def _fail(self, request: AgentRequest, chat: AgentChat, code: str, message: str) -> None:
        request.status, request.error = RunStatus.FAILED, code
        await self._uow.commit()
        await self._publish(request, chat, "run.failed", {"code": code, "message": message})
        await self._publish(request, chat, "run.finished", {"status": RunStatus.FAILED.value, "partial_reason": None})

    async def _publish(self, request: AgentRequest, chat: AgentChat, event: str, data: dict[str, Any]) -> None:
        payload = {
            **data,
            "run_id": request.agent_run_id,
            "client_message_id": str(request.client_message_id) if request.client_message_id else None,
        }
        await self._events.publish(chat_channel(chat.id), event, payload)

    # --- request preparation ---------------------------------------------------------------------

    async def _stream_factory(
        self, request: AgentRequest, chat: AgentChat
    ) -> Callable[[], AsyncIterator[AgentEvent]] | None:
        def session_id() -> str:
            assert chat.agent_session_id is not None
            return chat.agent_session_id

        key = request.idempotency_key
        if request.kind in {AgentRequestKind.ASSIGNMENT_CHAT, AgentRequestKind.ASSIGNMENT_QUESTIONS}:
            version = await self._uow.versions.get(chat.assignment_version_id) if chat.assignment_version_id else None
            assignment = await self._uow.assignments.get(version.assignment_id) if version else None
            if version is None or assignment is None:
                await self._fail(request, chat, "draft_not_found", "Черновик не найден")
                return None
            draft = await snapshot(self._uow, version)
            methodology = None
            if version.methodology_file_id:
                stored = await self._uow.files.get(version.methodology_file_id)
                methodology = await self._files.agent_link(stored) if stored else None
            if request.kind is AgentRequestKind.ASSIGNMENT_CHAT:
                chat_input = AssignmentChatInput(
                    teacher_id=assignment.teacher_id,
                    discipline_id=assignment.discipline_id,
                    assignment_version_id=version.id,
                    text=str(request.payload.get("text", "")),
                    submission_format=version.submission_format.value,
                    use_methodology=bool(request.payload.get("use_methodology", True)),
                    use_memory=bool(request.payload.get("use_memory", True)),
                    draft=draft,
                    methodology=methodology if request.payload.get("use_methodology", True) else None,
                )
                return lambda: self._agents.stream_assignment_message(session_id(), chat_input, key)
            questions_input = QuestionsGenerateInput(
                teacher_id=assignment.teacher_id,
                discipline_id=assignment.discipline_id,
                assignment_version_id=version.id,
                kind=str(request.payload.get("kind", "open")),
                count=int(request.payload.get("count", 3)),
                submission_format=version.submission_format.value,
                draft=draft,
                methodology=methodology,
            )
            return lambda: self._agents.stream_assignment_questions(session_id(), questions_input, key)

        attempt = await self._uow.attempts.get(chat.attempt_id) if chat.attempt_id else None
        if attempt is None:
            await self._fail(request, chat, "attempt_not_found", "Попытка не найдена")
            return None
        sandbox_access = None
        document = None
        if attempt.kind.is_code:

            async def on_status(status: str) -> None:
                await self._publish(request, chat, "sandbox.status", {"status": status})
                submission = await self._uow.submissions.get(attempt.submission_id)
                if submission is not None:
                    await notify_submission(
                        self._events,
                        submission,
                        "sandbox.status",
                        {"status": status},
                        teacher_only=True,
                        row_changed=False,
                    )

            sandbox = await self._pipeline.ensure_deployed(attempt, on_status)
            if sandbox is not None:
                sandbox_access = SandboxAccess(
                    gateway_url=f"{self._settings.sandbox_gateway_url.rstrip('/')}/{sandbox.id}",
                    token=self._tokens.issue_sandbox_token(
                        sandbox.id, attempt.id, timedelta(seconds=self._settings.sandbox_chat_token_ttl_s)
                    ),
                    workdir=sandbox.workdir or self._settings.sandbox_workdir,
                )
        elif attempt.file_id:
            stored = await self._uow.files.get(attempt.file_id)
            document = await self._files.agent_link(stored) if stored else None
        chat_payload = SubmissionChatInput(
            attempt_id=attempt.id,
            text=str(request.payload.get("text", "")),
            sandbox=sandbox_access,
            document=document,
            submission_format=attempt.kind.value,
        )
        return lambda: self._agents.stream_submission_message(session_id(), chat_payload, key)

    async def _individual_questions(self, request: AgentRequest) -> None:
        review = await self._uow.review_runs.get(request.review_run_id) if request.review_run_id else None
        if review is None or review.agent_run_id is None:
            request.status, request.error = RunStatus.FAILED, "review_not_found"
            await self._uow.commit()
            return
        try:
            request.agent_run_id = await self._agents.generate_individual_questions(
                review.agent_run_id, request.idempotency_key
            )
            request.status = RunStatus.RUNNING
        except Exception as exc:  # noqa: BLE001
            logger.warning("individual_questions_start_failed", error_type=type(exc).__name__)
            request.status, request.error = RunStatus.FAILED, "agent_unavailable"
        await self._uow.commit()
