import uuid
from typing import Any

from skillproof.application.interfaces.events import EventPublisher, assignment_channel, submission_channel
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.domain.assignments.entities import Assignment
from skillproof.domain.common.errors import NotFoundError
from skillproof.domain.submissions.entities import Submission, SubmissionAttempt

AUDIENCE_KEY = "_audience"
TEACHER_ONLY = "teacher"


async def load_teacher_submission(
    uow: UnitOfWork, teacher_id: uuid.UUID, submission_id: uuid.UUID
) -> tuple[Submission, Assignment, SubmissionAttempt]:
    submission = await uow.submissions.get(submission_id)
    assignment = await uow.assignments.get_for_teacher(submission.assignment_id, teacher_id) if submission else None
    attempt = (
        await uow.attempts.get(submission.current_attempt_id)
        if submission is not None and submission.current_attempt_id
        else None
    )
    if submission is None or assignment is None or attempt is None:
        raise NotFoundError("submission.not_found", "Сдача не найдена")
    return submission, assignment, attempt


async def notify_submission(
    events: EventPublisher,
    submission: Submission,
    event: str,
    data: dict[str, Any] | None = None,
    *,
    teacher_only: bool = False,
    row_changed: bool = True,
) -> None:
    """Publish a signal to ``submission:{id}`` and, if the table row changed, to ``assignment:{id}``."""
    payload: dict[str, Any] = {"submission_id": str(submission.id), **(data or {})}
    if teacher_only:
        payload[AUDIENCE_KEY] = TEACHER_ONLY
    await events.publish(submission_channel(submission.id), event, payload)
    if row_changed:
        await events.publish(
            assignment_channel(submission.assignment_id),
            "submission.updated",
            {"submission_id": str(submission.id), "student_id": str(submission.student_id), AUDIENCE_KEY: TEACHER_ONLY},
        )
