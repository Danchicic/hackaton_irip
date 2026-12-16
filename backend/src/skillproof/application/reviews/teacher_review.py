"""Teacher actions on screen 7: questions, feedback, grade, rerun (section 5.5)."""

import uuid

import structlog

from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.tasks import PROCESS_AGENT_REQUEST, START_REVIEW, TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.reviews.review import ReviewService
from skillproof.application.submissions.common import load_teacher_submission, notify_submission
from skillproof.domain.common.errors import ConflictError, NotFoundError, ValidationError
from skillproof.domain.common.ids import new_id
from skillproof.domain.reviews.entities import (
    AgentRequest,
    AgentRequestKind,
    Grade,
    IndividualQuestion,
    ReviewRun,
    RunStatus,
)
from skillproof.domain.reviews.rules import validate_grade
from skillproof.domain.submissions.entities import AttemptStatus

logger = structlog.get_logger()


class TeacherReviewService:
    def __init__(
        self, uow: UnitOfWork, events: EventPublisher, tasks: TaskQueue, reviews: ReviewService, clock: Clock
    ) -> None:
        self._uow = uow
        self._events = events
        self._tasks = tasks
        self._reviews = reviews
        self._clock = clock

    async def update_question(
        self,
        teacher_id: uuid.UUID,
        submission_id: uuid.UUID,
        question_id: uuid.UUID,
        text: str | None,
        visible: bool | None,
    ) -> IndividualQuestion:
        submission, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        question = await self._uow.individual_questions.get(question_id)
        if question is None or question.attempt_id != attempt.id:
            raise NotFoundError("individual_question.not_found", "Вопрос не найден")
        if text is not None and text.strip() != question.text:
            if not text.strip():
                raise ValidationError("individual_question.text.empty", "Текст пуст", {"text": "required"})
            question.text = text.strip()
            question.edited_at = self._clock.now()
        visibility_changed = visible is not None and visible != question.visible_to_student
        if visible is not None:
            question.visible_to_student = visible
        await self._uow.commit()
        await notify_submission(
            self._events,
            submission,
            "individual_questions.updated",
            teacher_only=not (visibility_changed or question.visible_to_student),
            row_changed=False,
        )
        return question

    async def set_questions_visibility(self, teacher_id: uuid.UUID, submission_id: uuid.UUID, visible: bool) -> None:
        submission, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        for question in await self._uow.individual_questions.list_by_attempt(attempt.id):
            question.visible_to_student = visible
        await self._uow.commit()
        await notify_submission(self._events, submission, "individual_questions.updated", row_changed=False)

    async def update_feedback(
        self,
        teacher_id: uuid.UUID,
        submission_id: uuid.UUID,
        feedback_id: uuid.UUID,
        text: str | None,
        visible: bool | None,
    ) -> None:
        submission, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        item = await self._uow.feedback.get(feedback_id)
        if item is None or item.attempt_id != attempt.id:
            raise NotFoundError("feedback.not_found", "Замечание не найдено")
        if text is not None and text.strip() != item.text:
            if not text.strip():
                raise ValidationError("feedback.text.empty", "Текст пуст", {"text": "required"})
            item.text = text.strip()
            item.edited_at = self._clock.now()
        visibility_changed = visible is not None and visible != item.visible_to_student
        if visible is not None:
            item.visible_to_student = visible
        await self._uow.commit()
        await notify_submission(
            self._events,
            submission,
            "feedback.updated",
            teacher_only=not (visibility_changed or item.visible_to_student),
            row_changed=False,
        )

    async def set_feedback_visibility(self, teacher_id: uuid.UUID, submission_id: uuid.UUID, visible: bool) -> None:
        submission, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        for item in await self._uow.feedback.list_by_attempt(attempt.id):
            item.visible_to_student = visible
        await self._uow.commit()
        await notify_submission(self._events, submission, "feedback.updated", row_changed=False)

    async def generate_questions(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> uuid.UUID:
        """Start one generation. While it runs, a repeated press returns the same request instead of a duplicate."""
        await self._uow.lock(f"individual_questions:{submission_id}")
        _, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        review = await self._uow.review_runs.latest_for_attempt(attempt.id)
        if (
            review is None
            or review.agent_run_id is None
            or review.status not in {RunStatus.COMPLETED, RunStatus.PARTIAL}
        ):
            raise ConflictError("review.not_completed", "Сначала дождитесь отчёта проверки")
        active = await self._uow.agent_requests.active_for_attempt(attempt.id, AgentRequestKind.INDIVIDUAL_QUESTIONS)
        if active is not None:
            return active.id
        request_id = new_id()
        request = AgentRequest(
            id=request_id,
            kind=AgentRequestKind.INDIVIDUAL_QUESTIONS,
            idempotency_key=f"iq:{request_id}",
            requested_by=teacher_id,
            attempt_id=attempt.id,
            review_run_id=review.id,
        )
        self._uow.agent_requests.add(request)
        await self._uow.commit()
        await self._tasks.enqueue(PROCESS_AGENT_REQUEST, request_id=str(request.id))
        return request.id

    async def grade(self, teacher_id: uuid.UUID, submission_id: uuid.UUID, value: int, comment: str | None) -> Grade:
        validate_grade(value)
        # a double click or a retry saves one grade instead of racing on the unique `attempt_id`
        await self._uow.lock(f"grade:{submission_id}")
        submission, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        if attempt.status is AttemptStatus.DEPLOYING:
            raise ConflictError("grade.attempt_deploying", "Работа ещё разворачивается")
        now = self._clock.now()
        grade = await self._uow.grades.get_for_attempt(attempt.id)
        cleaned = (comment or "").strip() or None
        if grade is None:
            grade = Grade(attempt_id=attempt.id, value=value, comment=cleaned, graded_by=teacher_id, graded_at=now)
            self._uow.grades.add(grade)
        else:
            grade.value, grade.comment, grade.graded_by, grade.graded_at = value, cleaned, teacher_id, now
        await self._uow.commit()
        logger.info("grade_saved", attempt_id=str(attempt.id), value=value)
        await notify_submission(self._events, submission, "grade.updated", {"value": value})
        return grade

    async def rerun_review(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> ReviewRun:
        await self._uow.lock(f"review:{submission_id}")
        submission, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        if attempt.status in {AttemptStatus.DEPLOYING, AttemptStatus.DEPLOY_FAILED}:
            raise ConflictError("review.not_available", "Работа не развёрнута")
        if await self._uow.review_runs.has_active(attempt.id):
            raise ConflictError("review.in_progress", "Проверка уже идёт")
        run = await self._reviews.create_run(attempt)
        await self._uow.commit()
        await self._tasks.enqueue(START_REVIEW, attempt_id=str(attempt.id), review_run_id=str(run.id))
        await notify_submission(self._events, submission, "review.status_changed", {"status": run.status.value})
        return run
