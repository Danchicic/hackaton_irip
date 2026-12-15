"""Executes queued ReviewAgent runs; resumes them from the last checkpoint after a crash."""

import asyncio
from typing import Any
from uuid import UUID

import structlog

from skillproof_agents.application.dto import IndividualQuestionsRequest, ReviewRequest, is_code_format
from skillproof_agents.application.graphs.common.llm import StructuredOutputError, TokenUsage
from skillproof_agents.application.graphs.review.graph import (
    TOOL_FAILURE_PREFIX,
    ReviewDeps,
    build_review_graph,
)
from skillproof_agents.application.interfaces.queue import ClaimedRun
from skillproof_agents.application.profile.service import ProfileService
from skillproof_agents.application.prompts import load_prompt
from skillproof_agents.application.reviews.more_questions import generate_more_questions
from skillproof_agents.application.reviews.result import build_review_result
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.runs.errors import AgentRunError
from skillproof_agents.application.runs.runtime import GraphRuntime
from skillproof_agents.domain.runs import AgentRun, RunError, RunOperation, RunStatus
from skillproof_agents.domain.tools import ToolCallStatus

logger = structlog.get_logger(__name__)


class ReviewProcessor:
    """Executes every queued run kind: reviews, extra individual questions and teacher profile updates."""

    def __init__(self, runtime: GraphRuntime, profile: ProfileService | None = None) -> None:
        self._rt = runtime
        self._profile = profile

    async def process(self, claimed: ClaimedRun) -> None:
        # Every log line of the run (model calls, tool calls) carries its id: the link from a call to its run.
        run = claimed.run
        with structlog.contextvars.bound_contextvars(run_id=str(run.id), operation=run.operation.value):
            await self._process(claimed)

    async def _process(self, claimed: ClaimedRun) -> None:
        run = claimed.run
        log = logger.bind(run_id=str(run.id), agent=run.agent.value, attempt_id=run.context.get("attempt_id"))
        if claimed.recovered and run.recovery_count > self._rt.limits.max_recoveries:
            await self._finish(
                run, RunStatus.FAILED, None, None, RunError("run.recovery_limit", "Превышено число восстановлений"), []
            )
            log.warning("run_recovery_limit")
            return
        log.info("run_started", recovered=claimed.recovered)
        try:
            if run.operation is RunOperation.REVIEW:
                await self._review(run, recovered=claimed.recovered)
            elif run.operation is RunOperation.INDIVIDUAL_QUESTIONS:
                await self._more_questions(run)
            elif run.operation is RunOperation.PROFILE_UPDATE and self._profile is not None:
                result = await self._profile.process(run)
                await self._finish(run, RunStatus.COMPLETED, result, None, None, [])
            else:
                raise AgentRunError("run.unsupported", f"Операция {run.operation} не выполняется обработчиком")
        except AgentRunError as exc:
            await self._finish(run, RunStatus.FAILED, None, None, RunError(exc.code, exc.message), [])
        except asyncio.CancelledError:
            # Lease lost or shutdown: the run stays `running` and is recovered after lease expiry.
            log.warning("run_interrupted")
            raise
        except Exception as exc:
            log.exception("run_crashed")
            await self._finish(
                run, RunStatus.FAILED, None, None, RunError("run.internal_error", type(exc).__name__), []
            )

    async def _review(self, run: AgentRun, *, recovered: bool) -> None:
        request = ReviewRequest.model_validate(run.input)
        prompt = load_prompt("review")
        async with self._rt.uow_factory() as uow:
            await uow.runs.mark_running(run.id, prompt_version=prompt.version, model=self._rt.models.model_name)
            await uow.commit()
        blocked: set[str] = set()
        if recovered:
            await self._rt.journal.reconcile_interrupted(run.id)
            calls = await self._rt.journal.list_calls(run.id)
            blocked = {c.scope for c in calls if c.status is ToolCallStatus.UNKNOWN}
        sandbox = None
        if is_code_format(request.submission_format) and request.sandbox is not None:
            sandbox = self._rt.sandboxes.create(request.sandbox, run_id=run.id)
        emitter = RunEmitter(run.id, None)
        deps = ReviewDeps(
            **self._rt.base_deps(
                run_id=run.id,
                emitter=emitter,
                prompt=prompt,
                max_tool_calls=self._rt.limits.max_tool_calls_per_run,
                max_steps=self._rt.limits.max_steps_per_requirement,
            ),
            sandbox=sandbox,
            blocked_scopes=blocked,
        )
        graph = build_review_graph(deps, self._rt.checkpointer)
        config: Any = self._rt.graph_config(f"review:{run.id}")
        snapshot = await graph.aget_state(config)
        state_request = request.model_dump(mode="json", exclude={"sandbox"})
        state_request["requirements"] = [r.model_dump(mode="json") for r in request.requirements]
        if not snapshot.next and snapshot.values.get("result"):
            # The graph finished but the process died before the result was stored.
            values = snapshot.values
            await self._finish(
                run,
                RunStatus(values.get("status", "completed")),
                values["result"],
                values["result"]["teacher"]["partial_reason"],
                None,
                emitter.stored_events(),
            )
            return
        graph_input = None if snapshot.next else {"request": state_request}
        try:
            async with asyncio.timeout(self._rt.limits.review_timeout_s):
                state = await graph.ainvoke(graph_input, config)
        except TimeoutError:
            snapshot = await graph.aget_state(config)
            await self._finish_timeout(run, dict(snapshot.values), request, emitter)
            return
        result = state["result"]
        status = RunStatus(state.get("status", "completed"))
        await self._finish(run, status, result, result["teacher"]["partial_reason"], None, emitter.stored_events())

    async def _finish_timeout(
        self, run: AgentRun, values: dict[str, Any], request: ReviewRequest, emitter: RunEmitter
    ) -> None:
        reason = "Превышено общее время проверки"
        by_id = {v["requirement_id"]: v for v in values.get("checked") or values.get("verdicts") or []}
        verdicts = [
            by_id.get(r.id)
            or {
                "requirement_id": r.id,
                "status": "not_checked",
                "explanation": f"{TOOL_FAILURE_PREFIX}: {reason.lower()}",
                "evidence_ids": [],
                "assumptions": [],
                "tool_failure": True,
            }
            for r in request.requirements
        ]
        evidence = [e.to_public() for e in await self._rt.journal.list_evidence([run.id])]
        valid = {e["id"] for e in evidence}
        for verdict in verdicts:
            verdict["evidence_ids"] = [e for e in verdict.get("evidence_ids", []) if e in valid]
            if verdict["status"] == "passed" and not verdict["evidence_ids"]:
                verdict["status"] = "not_checked"
        result = build_review_result(
            verdicts=verdicts,
            evidence=evidence,
            summary=values.get("summary") or "Проверка прервана по времени, отчёт неполный.",
            questions=values.get("questions") or [],
            feedback=values.get("feedback") or [],
            partial_reason=reason,
        )
        await self._finish(run, RunStatus.PARTIAL, result, reason, None, emitter.stored_events())

    async def _more_questions(self, run: AgentRun) -> None:
        prompt = load_prompt("review")
        async with self._rt.uow_factory() as uow:
            await uow.runs.mark_running(run.id, prompt_version=prompt.version, model=self._rt.models.model_name)
            source = await uow.runs.get(UUID(run.input["source_run_id"]))
            await uow.commit()
        if source is None or source.result is None:
            raise AgentRunError("run.not_found", "Исходная проверка не найдена")
        params = IndividualQuestionsRequest.model_validate(run.input)
        try:
            questions = await generate_more_questions(
                model=self._rt.models.create(),
                method=self._rt.models.structured_method,
                prompt=prompt,
                source_request=source.input,
                teacher_result=source.result.get("teacher", {}),
                count=params.count,
                instructions=params.text,
                usage=TokenUsage(self._rt.limits.token_budget),
            )
        except StructuredOutputError as exc:
            raise AgentRunError("questions.invalid_output", str(exc)[:500]) from exc
        result = {"teacher": {"individual_questions": questions}}
        await self._finish(run, RunStatus.COMPLETED, result, None, None, [])

    async def _finish(
        self,
        run: AgentRun,
        status: RunStatus,
        result: dict[str, Any] | None,
        partial_reason: str | None,
        error: RunError | None,
        events: list[dict[str, Any]],
    ) -> None:
        scrubbed = dict(run.input)
        if isinstance(scrubbed.get("sandbox"), dict):
            scrubbed["sandbox"] = {**scrubbed["sandbox"], "token": "***"}
        async with self._rt.uow_factory() as uow:
            await uow.runs.finish(
                run.id,
                status=status,
                result=result,
                events=events,
                partial_reason=partial_reason,
                error=error,
            )
            await uow.runs.update_input(run.id, scrubbed)
            await uow.commit()
        logger.info("run_finished", run_id=str(run.id), status=status.value)
