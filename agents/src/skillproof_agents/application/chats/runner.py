"""Runs chat graphs as background tasks detached from the SSE connection."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import structlog

from skillproof_agents.application.dto import (
    AssignmentMessageRequest,
    AssignmentQuestionsRequest,
    SubmissionMessageRequest,
    is_code_format,
)
from skillproof_agents.application.graphs.assignment.graph import AssignmentDeps, build_assignment_graph
from skillproof_agents.application.graphs.assistant.graph import (
    LIMIT_REASON,
    AssistantDeps,
    build_assistant_graph,
)
from skillproof_agents.application.prompts import load_prompt
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.runs.errors import AgentRunError
from skillproof_agents.application.runs.runtime import GraphRuntime
from skillproof_agents.domain.chat import ChatMessage, ChatRole, ChatSession
from skillproof_agents.domain.runs import AgentRun, RunError, RunStatus

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class ChatOutcome:
    status: RunStatus
    text: str
    draft: dict[str, Any] | None
    partial_reason: str | None = None


ChatRequest = AssignmentMessageRequest | AssignmentQuestionsRequest | SubmissionMessageRequest


class ChatRunner:
    def __init__(self, runtime: GraphRuntime) -> None:
        self._rt = runtime
        self._tasks: set[asyncio.Task[None]] = set()
        self._session_locks: dict[UUID, asyncio.Lock] = {}

    def launch(self, run: AgentRun, session: ChatSession, request: ChatRequest) -> None:
        self._rt.bus.open(run.id)
        emitter = RunEmitter(run.id, self._rt.bus)
        emitter.started()
        task = asyncio.create_task(self._execute(run, session, request, emitter), name=f"chat-run-{run.id}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def shutdown(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _execute(self, run: AgentRun, session: ChatSession, request: ChatRequest, emitter: RunEmitter) -> None:
        # Every log line of the run (model calls, tool calls) carries its id: the link from a call to its run.
        with structlog.contextvars.bound_contextvars(run_id=str(run.id), operation=run.operation.value):
            await self._execute_bound(run, session, request, emitter)

    async def _execute_bound(
        self, run: AgentRun, session: ChatSession, request: ChatRequest, emitter: RunEmitter
    ) -> None:
        log = logger.bind(run_id=str(run.id), agent=run.agent.value, thread_id=str(session.id))
        lock = self._session_locks.setdefault(session.id, asyncio.Lock())
        outcome: ChatOutcome
        error: RunError | None = None
        try:
            async with lock:
                log.info("run_started")
                async with asyncio.timeout(self._rt.limits.chat_timeout_s):
                    if isinstance(request, SubmissionMessageRequest):
                        outcome = await self._submission(run, session, request, emitter)
                    else:
                        outcome = await self._assignment(run, session, request, emitter)
        except AgentRunError as exc:
            error = RunError(exc.code, exc.message)
        except TimeoutError:
            error = RunError("run.timeout", "Превышено время ответа агента")
        except asyncio.CancelledError:
            error = RunError("run.cancelled", "Сервис остановлен во время ответа")
        except Exception as exc:
            log.exception("run_crashed")
            error = RunError("run.internal_error", f"Внутренняя ошибка агента: {type(exc).__name__}")
        try:
            if error is not None:
                emitter.error(error.code, error.message)
                outcome = ChatOutcome(RunStatus.FAILED, f"Не удалось получить ответ: {error.message}", None)
            await self._finish(run, session, emitter, outcome, error)
        finally:
            self._rt.bus.close(run.id)
            log.info("run_finished", status=outcome.status.value)

    async def _finish(
        self,
        run: AgentRun,
        session: ChatSession,
        emitter: RunEmitter,
        outcome: ChatOutcome,
        error: RunError | None,
    ) -> None:
        evidence = [e.to_public() for e in await self._rt.journal.list_evidence([run.id])]
        message = ChatMessage(
            id=uuid4(),
            session_id=session.id,
            role=ChatRole.ASSISTANT,
            text=outcome.text,
            created_at=self._rt.clock.now(),
            run_id=run.id,
            run_status=outcome.status.value,
            steps=list(emitter.steps),
            evidence=evidence,
            draft=outcome.draft,
        )
        if error is None:
            emitter.message_completed(message.id, outcome.text, evidence)
        emitter.finished(outcome.status.value, outcome.partial_reason)
        # Result, final status and the assistant message are stored in one transaction.
        async with self._rt.uow_factory() as uow:
            await uow.chats.add_message(message)
            await uow.runs.finish(
                run.id,
                status=outcome.status,
                result={"message_id": str(message.id)},
                events=emitter.stored_events(),
                partial_reason=outcome.partial_reason,
                error=error,
            )
            await uow.commit()

    async def _mark_running(self, run: AgentRun, prompt_version: str) -> None:
        async with self._rt.uow_factory() as uow:
            await uow.runs.mark_running(run.id, prompt_version=prompt_version, model=self._rt.models.model_name)
            await uow.commit()

    async def _assignment(
        self,
        run: AgentRun,
        session: ChatSession,
        request: AssignmentMessageRequest | AssignmentQuestionsRequest,
        emitter: RunEmitter,
    ) -> ChatOutcome:
        prompt = load_prompt("assignment")
        await self._mark_running(run, prompt.version)
        teacher_id = session.teacher_id or ""
        discipline_id = session.discipline_id or ""
        memory = self._rt.memory

        async def list_memory() -> list[dict[str, Any]]:
            return await memory.rules_for_context(teacher_id, discipline_id)

        async def search_memory(query: str, limit: int) -> list[dict[str, Any]]:
            return await memory.search(teacher_id, discipline_id, query, limit)

        deps = AssignmentDeps(
            **self._rt.base_deps(
                run_id=run.id,
                emitter=emitter,
                prompt=prompt,
                max_tool_calls=self._rt.limits.max_tool_calls_per_chat_message,
                max_steps=self._rt.limits.max_tool_calls_per_chat_message,
            ),
            list_memory=list_memory,
            search_memory=search_memory,
            profile_lock=self._rt.profile_lock,
            now=self._rt.clock.now,
        )
        graph = build_assignment_graph(deps, self._rt.checkpointer, self._rt.store)
        is_questions = isinstance(request, AssignmentQuestionsRequest)
        state_request: dict[str, Any] = {
            "mode": "questions" if is_questions else "message",
            "text": request.text or "",
            "message_ref": f"message:{run.context.get('teacher_message_id', run.id)}",
            # Owner and discipline come from the verified session, never from the model or the message.
            "teacher_id": teacher_id,
            "discipline_id": discipline_id,
            "draft": request.draft.model_dump(mode="json"),
            "submission_format": request.submission_format,
            "use_methodology": request.use_methodology,
            "use_memory": request.use_memory,
            "methodology": request.methodology.model_dump(mode="json") if request.methodology else None,
            "kind": request.kind if isinstance(request, AssignmentQuestionsRequest) else None,
            "count": request.count if isinstance(request, AssignmentQuestionsRequest) else None,
        }
        state = await graph.ainvoke(
            {"request": state_request, "proposal": None, "errors": [], "attempts": 0, "scratch": []},
            self._rt.graph_config(f"assignment:{session.id}"),
        )
        return ChatOutcome(RunStatus.COMPLETED, state.get("reply", ""), state.get("draft_event"))

    async def _submission(
        self, run: AgentRun, session: ChatSession, request: SubmissionMessageRequest, emitter: RunEmitter
    ) -> ChatOutcome:
        prompt = load_prompt("assistant")
        await self._mark_running(run, prompt.version)
        report, requirements = await self._report(session)
        sandbox = None
        if is_code_format(request.submission_format) and request.sandbox is not None:
            sandbox = self._rt.sandboxes.create(request.sandbox, run_id=run.id)
        known = await self._known_evidence(session, run)
        deps = AssistantDeps(
            **self._rt.base_deps(
                run_id=run.id,
                emitter=emitter,
                prompt=prompt,
                max_tool_calls=self._rt.limits.max_tool_calls_per_chat_message,
                max_steps=self._rt.limits.max_tool_calls_per_chat_message,
            ),
            sandbox=sandbox,
            report=report,
            known_evidence_ids=known,
        )
        graph = build_assistant_graph(deps, self._rt.checkpointer)
        state_request = {
            "text": request.text,
            "submission_format": request.submission_format,
            "document": request.document.model_dump(mode="json") if request.document else None,
            "sandbox_status": request.sandbox.status if request.sandbox else None,
            "requirements": [r.model_dump(mode="json") for r in request.requirements]
            if request.requirements
            else requirements,
        }
        state = await graph.ainvoke({"request": state_request}, self._rt.graph_config(f"submission:{session.id}"))
        exhausted = bool(state.get("exhausted"))
        return ChatOutcome(
            RunStatus.PARTIAL if exhausted else RunStatus.COMPLETED,
            state.get("reply", ""),
            state.get("draft"),
            LIMIT_REASON if exhausted else None,
        )

    async def _report(self, session: ChatSession) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        if session.review_run_id is None:
            return None, []
        async with self._rt.uow_factory() as uow:
            review = await uow.runs.get(session.review_run_id)
        if review is None:
            return None, []
        requirements = list(review.input.get("requirements", []))
        if review.result is None or review.status is RunStatus.FAILED:
            return None, requirements
        teacher = dict(review.result.get("teacher", {}))
        teacher["run_id"] = str(review.id)
        return teacher, requirements

    async def _known_evidence(self, session: ChatSession, run: AgentRun) -> Callable[[], Awaitable[set[str]]]:
        async def known() -> set[str]:
            async with self._rt.uow_factory() as uow:
                runs = await uow.runs.list_for_session(session.id)
            run_ids = [r.id for r in runs] + [run.id]
            if session.review_run_id is not None:
                run_ids.append(session.review_run_id)
            return {str(e.id) for e in await self._rt.journal.list_evidence(run_ids)}

        return known
