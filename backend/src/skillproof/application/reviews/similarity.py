"""Duplicate detection (section 8.1). The result is a signal for ReviewAgent, not a grade."""

import uuid

import structlog

from skillproof.application.files.archive import normalize_archive
from skillproof.application.files.service import FileService, archive_limits
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.similarity import SimilarityChecker, SourceFiles
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.config import Settings
from skillproof.domain.assignments.entities import AssignmentVersion
from skillproof.domain.common.errors import NotFoundError
from skillproof.domain.reviews.entities import SimilarityResult
from skillproof.domain.submissions.entities import SubmissionAttempt

logger = structlog.get_logger()


class SimilarityService:
    def __init__(
        self,
        uow: UnitOfWork,
        checker: SimilarityChecker,
        storage: FileStorage,
        agents: AgentClient,
        files: FileService,
        settings: Settings,
    ) -> None:
        self._uow = uow
        self._checker = checker
        self._storage = storage
        self._agents = agents
        self._files = files
        self._settings = settings

    async def compute(self, attempt_id: uuid.UUID) -> SimilarityResult | None:
        attempt = await self._uow.attempts.get(attempt_id)
        submission = await self._uow.submissions.get(attempt.submission_id) if attempt else None
        if attempt is None or submission is None:
            return None
        subject = await self._text_of(attempt)
        if subject is None:
            return None
        candidates: list[tuple[uuid.UUID, SourceFiles]] = []
        for other in await self._uow.attempts.list_current_for_assignment(submission.assignment_id):
            if other.submission_id == submission.id:
                continue
            sources = await self._text_of(other)
            if sources:
                candidates.append((other.id, sources))
        version = await self._uow.versions.get(attempt.assignment_version_id)
        template = await self._template(version, attempt) if version is not None else None
        outcome = self._checker.compare(subject, candidates, template)
        result = await self._uow.similarity.get_for_attempt(attempt.id)
        if result is None:
            result = SimilarityResult(attempt_id=attempt.id, score=outcome.score)
            self._uow.similarity.add(result)
        result.score = outcome.score
        result.matches = outcome.matches
        result.excluded_template = template is not None
        await self._uow.commit()
        logger.info("similarity_computed", attempt_id=str(attempt.id), score=round(outcome.score, 3))
        return result

    async def compute_assignment(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> int:
        """«Запустить сравнение»: recompute every current attempt of the assignment against the others."""
        if await self._uow.assignments.get_for_teacher(assignment_id, teacher_id) is None:
            raise NotFoundError("assignment.not_found", "Работа не найдена")
        count = 0
        for attempt in await self._uow.attempts.list_current_for_assignment(assignment_id):
            if await self.compute(attempt.id) is not None:
                count += 1
        logger.info("similarity_assignment_computed", assignment_id=str(assignment_id), attempts=count)
        return count

    async def _template(self, version: AssignmentVersion, attempt: SubmissionAttempt) -> SourceFiles | None:
        """Teacher's starter code (ZIP) for code formats; the methodology document for document submissions."""
        if attempt.kind.is_code:
            if version.template_file_id is None:
                return None
            stored = await self._uow.files.get(version.template_file_id)
            if stored is None:
                return None
            data = await self._storage.get(stored.bucket, stored.object_key)
            normalized, _ = normalize_archive(data, archive_limits(self._settings))
            return self._checker.sources_from_archive(normalized)
        if version.methodology_file_id is None:
            return None
        text = await self._document_text(version.methodology_file_id)
        return [("methodology", text)] if text else None

    async def _text_of(self, attempt: SubmissionAttempt) -> SourceFiles | None:
        if attempt.archive_file_id is not None:
            stored = await self._uow.files.get(attempt.archive_file_id)
            if stored is None:
                return None
            return self._checker.sources_from_archive(await self._storage.get(stored.bucket, stored.object_key))
        if attempt.file_id is not None:
            stored = await self._uow.files.get(attempt.file_id)
            text = await self._document_text(attempt.file_id)
            return [(stored.original_name if stored else "document", text)] if text else None
        return None

    async def _document_text(self, file_id: uuid.UUID) -> str | None:
        stored = await self._uow.files.get(file_id)
        if stored is None:
            return None
        try:
            inspection = await self._agents.inspect_document(await self._files.agent_link(stored))
        except Exception as exc:  # noqa: BLE001 - similarity is best effort
            logger.warning("similarity_document_unavailable", file_id=str(file_id), error_type=type(exc).__name__)
            return None
        return inspection.text
