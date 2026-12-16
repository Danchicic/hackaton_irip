"""ReviewAgent runs: start after deploy/upload, poll results (section 8)."""

import uuid
from datetime import timedelta
from typing import Any

import structlog

from skillproof.application.dto.agents import AgentRunState, ReviewInput, SandboxAccess
from skillproof.application.files.service import FileService
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.security import TokenService
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.pipeline.runner import PipelineService
from skillproof.application.reviews.similarity import SimilarityService
from skillproof.application.submissions.common import notify_submission
from skillproof.config import Settings
from skillproof.domain.assignments.entities import FeedbackMode, ScenarioStatus
from skillproof.domain.reviews.entities import (
    AgentRequest,
    AgentRequestKind,
    IndividualQuestion,
    RequirementResult,
    RequirementResultStatus,
    ReviewRun,
    RunStatus,
    StudentFeedbackItem,
)
from skillproof.domain.reviews.rules import similarity_level
from skillproof.domain.submissions.entities import AttemptStatus, SubmissionAttempt

logger = structlog.get_logger()


def _uuid(raw: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        return None


class ReviewService:
    def __init__(
        self,
        uow: UnitOfWork,
        agents: AgentClient,
        events: EventPublisher,
        tokens: TokenService,
        files: FileService,
        similarity: SimilarityService,
        pipeline: PipelineService,
        clock: Clock,
        settings: Settings,
    ) -> None:
        self._uow = uow
        self._agents = agents
        self._events = events
        self._tokens = tokens
        self._files = files
        self._similarity = similarity
        self._pipeline = pipeline
        self._clock = clock
        self._settings = settings

    async def create_run(self, attempt: SubmissionAttempt) -> ReviewRun:
        number = await self._uow.review_runs.count_for_attempt(attempt.id) + 1
        run = ReviewRun(attempt_id=attempt.id, number=number, idempotency_key=f"review:{attempt.id}:{number}")
        self._uow.review_runs.add(run)
        return run

    async def start(self, attempt_id: uuid.UUID, review_run_id: uuid.UUID | None = None) -> None:
        """Task ``start_review``: similarity first (its result goes to the agent), then the agent run."""
        attempt = await self._uow.attempts.get(attempt_id)
        if attempt is None or attempt.status in {AttemptStatus.DEPLOYING, AttemptStatus.DEPLOY_FAILED}:
            return
        structlog.contextvars.bind_contextvars(attempt_id=str(attempt.id))
        try:
            similarity = await self._similarity.compute(attempt.id)
        except Exception as exc:  # noqa: BLE001 - similarity never blocks the review
            logger.warning("similarity_failed", error_type=type(exc).__name__)
            similarity = None

        run = await self._uow.review_runs.get(review_run_id) if review_run_id else None
        if run is None:
            latest = await self._uow.review_runs.latest_for_attempt(attempt.id)
            if latest is not None and latest.status is RunStatus.QUEUED and latest.agent_run_id is None:
                run = latest
            else:
                run = await self.create_run(attempt)
        if run.agent_run_id is not None:
            return
        await self._uow.commit()
        submission = await self._uow.submissions.get(attempt.submission_id)
        assert submission is not None

        try:
            payload = await self._review_input(attempt, similarity)
            run.agent_run_id = await self._agents.start_review(payload, run.idempotency_key)
        except Exception as exc:  # noqa: BLE001 - a failed review must not block grading
            logger.warning("review_start_failed", error_type=type(exc).__name__)
            run.status = RunStatus.FAILED
            run.error = f"Не удалось запустить проверку: {type(exc).__name__}"
            run.finished_at = self._clock.now()
        attempt_reviewed = run.status.is_terminal and attempt.status is AttemptStatus.REVIEWING
        if attempt_reviewed:
            attempt.status = AttemptStatus.REVIEWED
        await self._uow.commit()
        logger.info("review_run_started", review_run_id=str(run.id), agent_run_id=run.agent_run_id)
        await notify_submission(self._events, submission, "review.status_changed", {"status": run.status.value})
        if attempt_reviewed:
            await notify_submission(
                self._events, submission, "submission.status_changed", {"status": attempt.status.value}
            )

    async def poll(self) -> None:
        """Task ``poll_agent_runs``: unfinished review runs and individual question generations."""
        for run in await self._uow.review_runs.list_unfinished():
            if run.agent_run_id is None:
                continue
            try:
                state = await self._agents.get_run(run.agent_run_id)
            except Exception as exc:  # noqa: BLE001
                logger.warning("agent_run_poll_failed", agent_run_id=run.agent_run_id, error_type=type(exc).__name__)
                continue
            await self._apply_review_state(run, state)
        for request in await self._uow.agent_requests.list_unfinished(AgentRequestKind.INDIVIDUAL_QUESTIONS):
            if request.agent_run_id is None:
                continue
            try:
                state = await self._agents.get_run(request.agent_run_id)
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "agent_run_poll_failed", agent_run_id=request.agent_run_id, error_type=type(exc).__name__
                )
                continue
            await self._apply_questions_state(request, state)

    async def _apply_review_state(self, run: ReviewRun, state: AgentRunState) -> None:
        if state.status == run.status:
            return
        attempt = await self._uow.attempts.get(run.attempt_id)
        assert attempt is not None
        submission = await self._uow.submissions.get(attempt.submission_id)
        assert submission is not None
        run.status = state.status
        if state.status.is_terminal:
            run.finished_at = self._clock.now()
            run.partial_reason = state.partial_reason
            if state.error:
                run.error = str(state.error.get("message") or state.error.get("code") or "error")
            if state.result:
                await self._save_result(run, attempt, state.result)
        attempt_reviewed = state.status.is_terminal and attempt.status is AttemptStatus.REVIEWING
        if attempt_reviewed:
            attempt.status = AttemptStatus.REVIEWED
        await self._uow.commit()
        logger.info("review_run_updated", review_run_id=str(run.id), status=run.status.value)
        await notify_submission(self._events, submission, "review.status_changed", {"status": run.status.value})
        if attempt_reviewed:
            await notify_submission(
                self._events, submission, "submission.status_changed", {"status": attempt.status.value}
            )
        if state.status.is_terminal and state.result:
            await notify_submission(
                self._events, submission, "individual_questions.updated", teacher_only=True, row_changed=False
            )
            await notify_submission(self._events, submission, "feedback.updated", teacher_only=True, row_changed=False)

    async def _save_result(self, run: ReviewRun, attempt: SubmissionAttempt, result: dict[str, Any]) -> None:
        teacher = result.get("teacher") or {}
        student = result.get("student") or {}
        version_requirements = {
            r.id for r in await self._uow.requirements.list_by_version(attempt.assignment_version_id)
        }
        evidence_by_id = {str(e.get("id")): e for e in teacher.get("evidence") or [] if isinstance(e, dict)}
        passed = 0
        failed: set[uuid.UUID] = set()
        for item in teacher.get("requirements") or []:
            rid = _uuid(item.get("requirement_id"))
            if rid is None or rid not in version_requirements:
                continue
            try:
                status = RequirementResultStatus(item.get("status"))
            except ValueError:
                status = RequirementResultStatus.NOT_CHECKED
            passed += status is RequirementResultStatus.PASSED
            if status is RequirementResultStatus.FAILED:
                failed.add(rid)
            evidence = [evidence_by_id.get(str(eid), {"id": str(eid)}) for eid in item.get("evidence_ids") or []]
            self._uow.requirement_results.add(
                RequirementResult(
                    review_run_id=run.id,
                    requirement_id=rid,
                    status=status,
                    explanation=item.get("explanation"),
                    evidence=evidence,
                )
            )
        run.requirements_passed = int(teacher.get("requirements_passed", passed))
        run.requirements_total = int(teacher.get("requirements_total", len(version_requirements)))
        run.teacher_summary = teacher.get("summary")
        run.partial_reason = run.partial_reason or teacher.get("partial_reason")
        run.report = teacher
        for q in teacher.get("individual_questions") or []:
            if isinstance(q, dict) and q.get("text"):
                self._uow.individual_questions.add(
                    IndividualQuestion(
                        attempt_id=attempt.id,
                        review_run_id=run.id,
                        text=str(q["text"]),
                        basis=q.get("basis"),
                        reference_answer=q.get("reference_answer"),
                    )
                )
        version = await self._uow.versions.get(attempt.assignment_version_id)
        auto = version is not None and version.feedback_mode is FeedbackMode.AUTO
        # A new review replaces the agent's untouched remarks of earlier runs of this attempt: the teacher sees
        # the current findings, not a pile of old ones. Remarks the teacher edited or published stay.
        for old in await self._uow.feedback.list_by_attempt(attempt.id):
            if old.review_run_id != run.id and old.edited_at is None and not old.visible_to_student:
                await self._uow.feedback.delete(old)
        for f in student.get("feedback") or []:
            if isinstance(f, dict) and f.get("text"):
                rid = _uuid(f.get("requirement_id"))
                if rid not in failed:
                    # A remark exists only for a confirmed violation of an approved criterion. `not_checked`
                    # (launch error, unavailable model or tool) or an unknown criterion never becomes a remark.
                    logger.warning("feedback_without_failed_requirement_dropped", requirement_id=str(rid))
                    continue
                self._uow.feedback.add(
                    StudentFeedbackItem(
                        attempt_id=attempt.id,
                        review_run_id=run.id,
                        requirement_id=rid,
                        text=str(f["text"]),
                        visible_to_student=auto,
                    )
                )

    async def _apply_questions_state(self, request: AgentRequest, state: AgentRunState) -> None:
        if state.status == request.status:
            return
        request.status = state.status
        added = 0
        if state.status.is_terminal and state.result and request.attempt_id:
            teacher = state.result.get("teacher") or {}
            for q in teacher.get("individual_questions") or []:
                if isinstance(q, dict) and q.get("text"):
                    self._uow.individual_questions.add(
                        IndividualQuestion(
                            attempt_id=request.attempt_id,
                            review_run_id=request.review_run_id,
                            agent_request_id=request.id,
                            text=str(q["text"]),
                            basis=q.get("basis"),
                            reference_answer=q.get("reference_answer"),
                        )
                    )
                    added += 1
        if state.error:
            request.error = str(state.error.get("message") or state.error.get("code"))
        await self._uow.commit()
        attempt = await self._uow.attempts.get(request.attempt_id) if request.attempt_id else None
        submission = await self._uow.submissions.get(attempt.submission_id) if attempt else None
        if submission is not None and state.status.is_terminal:
            await notify_submission(
                self._events,
                submission,
                "individual_questions.updated",
                {"added": added, "status": state.status.value},
                teacher_only=True,
                row_changed=False,
            )

    async def _review_input(self, attempt: SubmissionAttempt, similarity: Any) -> ReviewInput:
        version = await self._uow.versions.get(attempt.assignment_version_id)
        assert version is not None
        requirements = [
            {"id": str(r.id), "position": r.position, "text": r.text, "check_hint": r.check_hint}
            for r in await self._uow.requirements.list_by_version(version.id)
        ]
        scenarios = [
            {
                "id": str(s.id),
                "title": s.title,
                "conditions": s.conditions,
                "steps": s.steps,
                "expected": s.expected,
            }
            for s in await self._uow.scenarios.list_by_version(version.id)
            if s.status is ScenarioStatus.APPROVED
        ]
        similarity_payload = None
        if similarity is not None:
            similarity_payload = {
                "score": similarity.score,
                "level": similarity_level(
                    similarity.score, self._settings.similarity_moderate, self._settings.similarity_high
                ).value,
                "matches": similarity.matches,
                "excluded_template": similarity.excluded_template,
            }
        sandbox_access = None
        document = None
        if attempt.kind.is_code:
            sandbox = await self._pipeline.ensure_deployed(attempt)
            if sandbox is not None:
                sandbox_access = SandboxAccess(
                    gateway_url=f"{self._settings.sandbox_gateway_url.rstrip('/')}/{sandbox.id}",
                    token=self._tokens.issue_sandbox_token(
                        sandbox.id, attempt.id, timedelta(seconds=self._settings.sandbox_token_ttl_s)
                    ),
                    workdir=sandbox.workdir or self._settings.sandbox_workdir,
                )
        elif attempt.file_id is not None:
            stored = await self._uow.files.get(attempt.file_id)
            if stored is not None:
                document = await self._files.agent_link(stored)
        return ReviewInput(
            attempt_id=attempt.id,
            assignment_version_id=version.id,
            submission_format=attempt.kind.value,
            feedback_mode=version.feedback_mode.value,
            requirements=requirements,
            scenarios=scenarios,
            repo_url=attempt.repo_url,
            commit_sha=attempt.commit_sha,
            sandbox=sandbox_access,
            document=document,
            similarity=similarity_payload,
        )
