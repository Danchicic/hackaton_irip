import uuid

import structlog

from skillproof.application.detection.service import AiDetectionScheduler
from skillproof.application.dto.submissions import SubmitInput, SubmitResult
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.code_hosting import CodeHostingChecker
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.tasks import RUN_PIPELINE, START_REVIEW, TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.submissions.common import notify_submission
from skillproof.config import Settings
from skillproof.domain.assignments.entities import Assignment, AssignmentVersion, SubmissionFormat
from skillproof.domain.common.errors import ConflictError, NotFoundError, ValidationError
from skillproof.domain.common.files import FileKind
from skillproof.domain.submissions import rules
from skillproof.domain.submissions.entities import (
    STAGE_ORDER,
    AttemptStatus,
    PipelineRun,
    PipelineStage,
    StageCode,
    Submission,
    SubmissionAttempt,
)

logger = structlog.get_logger()


class SubmissionService:
    def __init__(
        self,
        uow: UnitOfWork,
        tasks: TaskQueue,
        events: EventPublisher,
        storage: FileStorage,
        hosting: CodeHostingChecker,
        detection: AiDetectionScheduler,
        clock: Clock,
        settings: Settings,
    ) -> None:
        self._uow = uow
        self._detection = detection
        self._tasks = tasks
        self._events = events
        self._storage = storage
        self._hosting = hosting
        self._clock = clock
        self._settings = settings

    async def submit(self, student_id: uuid.UUID, assignment_id: uuid.UUID, data: SubmitInput) -> SubmitResult:
        """New attempt. A retry with the same ``idempotency_key`` returns the attempt it created (no duplicate).

        Concurrent submits of one student to one assignment run one after another (double click, retry after a
        lost response), so attempt numbers stay gapless and a repeated key is always seen.
        """
        await self._uow.lock(f"submission:{assignment_id}:{student_id}")
        assignment, version = await self._load_for_student(student_id, assignment_id)
        now = self._clock.now()
        submission = await self._uow.submissions.get_by_student(assignment.id, student_id)
        if submission is not None and data.idempotency_key:
            existing = await self._uow.attempts.get_by_idempotency_key(submission.id, data.idempotency_key)
            if existing is not None:
                logger.info("submission_replayed", attempt_id=str(existing.id), number=existing.number)
                return SubmitResult(submission_id=submission.id, attempt_id=existing.id, replayed=True)
        has_submission = submission is not None and submission.current_attempt_id is not None
        rules.ensure_can_submit(version.deadline_at, now, has_submission)

        repo_url: str | None = None
        file_id: uuid.UUID | None = None
        if version.submission_format is SubmissionFormat.GITHUB:
            if not data.repo_url or data.file_id:
                raise ValidationError(
                    "submission.repo_url.required", "Нужна ссылка на репозиторий", {"repo_url": "required"}
                )
            repo_url, owner, repo = rules.normalize_github_url(data.repo_url)
            if self._settings.github_check_enabled and await self._hosting.is_public_repository(owner, repo) is False:
                raise ValidationError(
                    "submission.repo_not_public", "Репозиторий не найден или закрыт", {"repo_url": "not_public"}
                )
        else:
            is_archive = version.submission_format is SubmissionFormat.ARCHIVE
            if not data.file_id or data.repo_url:
                message = "Выберите ZIP-архив проекта" if is_archive else "Нужен файл работы"
                raise ValidationError("submission.file.required", message, {"file_id": "required"})
            expected_kind = FileKind.PROJECT_ARCHIVE if is_archive else FileKind.SUBMISSION
            stored = await self._uow.files.get(data.file_id)
            if stored is None or stored.kind is not expected_kind or stored.uploaded_by != student_id:
                raise ValidationError("submission.file.not_found", "Файл не найден", {"file_id": "not_found"})
            file_id = stored.id

        if submission is None:
            submission = Submission(assignment_id=assignment.id, student_id=student_id)
            self._uow.submissions.add(submission)
            await self._uow.flush()
        # GitHub and ZIP projects are deployed into a sandbox first; documents go straight to the review.
        is_code = version.submission_format.is_code
        attempt = SubmissionAttempt(
            submission_id=submission.id,
            number=await self._uow.attempts.next_number(submission.id),
            assignment_version_id=version.id,
            kind=version.submission_format,
            submitted_at=now,
            status=AttemptStatus.DEPLOYING if is_code else AttemptStatus.REVIEWING,
            repo_url=repo_url,
            file_id=file_id,
            comment=(data.comment or "").strip() or None,
            idempotency_key=data.idempotency_key or None,
        )
        self._uow.attempts.add(attempt)
        await self._uow.flush()
        run = await self._new_run(attempt, number=1) if is_code else None
        # The previous attempt's percent disappears with the switch of ``current_attempt_id``.
        detect_now = self._detection.register(attempt)
        submission.current_attempt_id = attempt.id
        await self._uow.commit()

        if run is not None:
            await self._tasks.enqueue(RUN_PIPELINE, attempt_id=str(attempt.id), run_id=str(run.id))
        else:
            await self._tasks.enqueue(START_REVIEW, attempt_id=str(attempt.id))
        if detect_now:  # a separate task: never delays the review
            await self._detection.enqueue(attempt.id)
        await notify_submission(self._events, submission, "submission.status_changed", {"status": attempt.status.value})
        logger.info("submission_created", attempt_id=str(attempt.id), number=attempt.number, kind=attempt.kind.value)
        return SubmitResult(submission_id=submission.id, attempt_id=attempt.id)

    async def rerun_pipeline(self, student_id: uuid.UUID, assignment_id: uuid.UUID) -> None:
        submission, attempt = await self._current_attempt(student_id, assignment_id)
        if not attempt.kind.is_code or attempt.status is not AttemptStatus.DEPLOY_FAILED:
            raise ConflictError(
                "pipeline.rerun.not_allowed", "Перезапуск доступен только после неудачного развёртывания"
            )
        run = await self._new_run(attempt, number=await self._uow.pipeline_runs.next_number(attempt.id))
        attempt.status = AttemptStatus.DEPLOYING
        await self._uow.commit()
        await self._tasks.enqueue(RUN_PIPELINE, attempt_id=str(attempt.id), run_id=str(run.id))
        await notify_submission(self._events, submission, "submission.status_changed", {"status": attempt.status.value})

    async def stage_log(self, student_id: uuid.UUID, assignment_id: uuid.UUID, code: StageCode) -> str:
        _, attempt = await self._current_attempt(student_id, assignment_id)
        run = await self._uow.pipeline_runs.latest_for_attempt(attempt.id)
        stage = await self._uow.pipeline_stages.get_by_code(run.id, code) if run else None
        if stage is None:
            raise NotFoundError("pipeline.stage.not_found", "Этап не найден")
        if stage.log_file_id is not None:
            stored = await self._uow.files.get(stage.log_file_id)
            if stored is not None:
                return (await self._storage.get(stored.bucket, stored.object_key)).decode("utf-8", errors="replace")
        return stage.log_tail or ""

    async def _new_run(self, attempt: SubmissionAttempt, number: int) -> PipelineRun:
        run = PipelineRun(attempt_id=attempt.id, number=number)
        self._uow.pipeline_runs.add(run)
        await self._uow.flush()
        for position, code in enumerate(STAGE_ORDER, start=1):
            self._uow.pipeline_stages.add(PipelineStage(run_id=run.id, code=code, position=position))
        return run

    async def _load_for_student(
        self, student_id: uuid.UUID, assignment_id: uuid.UUID
    ) -> tuple[Assignment, AssignmentVersion]:
        student = await self._uow.users.get(student_id)
        assignment = await self._uow.assignments.get(assignment_id)
        if (
            student is None
            or assignment is None
            or assignment.deleted_at is not None
            or assignment.published_version_id is None
            or assignment.group_id != student.group_id
        ):
            raise NotFoundError("assignment.not_found", "Работа не найдена")
        version = await self._uow.versions.get(assignment.published_version_id)
        assert version is not None
        return assignment, version

    async def _current_attempt(
        self, student_id: uuid.UUID, assignment_id: uuid.UUID
    ) -> tuple[Submission, SubmissionAttempt]:
        assignment, _ = await self._load_for_student(student_id, assignment_id)
        submission = await self._uow.submissions.get_by_student(assignment.id, student_id)
        attempt = (
            await self._uow.attempts.get(submission.current_attempt_id)
            if submission and submission.current_attempt_id
            else None
        )
        if submission is None or attempt is None:
            raise NotFoundError("submission.not_found", "Работа ещё не сдана")
        return submission, attempt
