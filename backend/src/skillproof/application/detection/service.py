"""AI-generation probability of the current attempt (docs/specs/irip-final/04-ai-detection.md).

``AiDetectionScheduler`` is called where the input appears: on submission (document) and after the GitHub
snapshot is saved by the pipeline. ``AiDetectionService.run`` is the separate background task
``detect_ai_generation``: it never blocks deployment, the review, questions or feedback, and its result is
not read by any of them.

Consistency. One row per attempt. A run claims the row (``SELECT … FOR UPDATE``), prepares the input from the
stored snapshot, calls the detector and writes the result only if the row still has the ``generation`` it
claimed: a new snapshot, a redeploy or the teacher's re-run bump it, so a stale result is dropped. A redelivered
task finds the row finished or freshly claimed and does nothing. Failures are retried with backoff by the
``sweep_ai_detections`` schedule, then the row becomes ``failed`` with a safe reason.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import structlog

from skillproof.application.detection.code_input import (
    LIMITING_REASONS,
    READ_LIMIT,
    UNSUPPORTED_LANGUAGE,
    VOLUME_LIMIT,
    CodeLimits,
    PreparedCode,
    SnapshotUnreadableError,
    prepare_code,
    read_template,
)
from skillproof.application.detection.text_input import PreparedText, is_russian, letters, prepare_text
from skillproof.application.dto.detection import AiDetectionInputDTO
from skillproof.application.files.archive import normalize_archive
from skillproof.application.files.service import MB, FileService, archive_limits
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.detector import DetectorClient, DetectorError
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.tasks import DETECT_AI_GENERATION, TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.reviews.source import MAX_FILE_BYTES, MAX_FILES
from skillproof.application.submissions.common import load_teacher_submission, notify_submission
from skillproof.config import Settings
from skillproof.domain.common.errors import ConflictError, NotFoundError, ValidationError
from skillproof.domain.detection import rules
from skillproof.domain.detection.entities import AiDetection, AiDetectionKind, AiDetectionStatus
from skillproof.domain.submissions.entities import Submission, SubmissionAttempt

logger = structlog.get_logger()

EVENT = "ai_detection.updated"
INPUT_PREFIX = "ai-detection/inputs"
# Version of SkillProof's preparation; the detector adds its own windowing/aggregation version.
PREP_VERSION = {AiDetectionKind.CODE: "skillproof-code-prep-1", AiDetectionKind.TEXT: "skillproof-text-prep-2"}
NOT_APPLICABLE_REASON = "Для ZIP-архива с компьютера вероятность ИИ-генерации не рассчитывается"
DISABLED_REASON = "Детектор выключен в конфигурации"
SUPERSEDED_REASON = "Попытка заменена пересдачей до расчёта"
NO_SNAPSHOT_REASON = "Снимок репозитория не получен: развёртывание остановилось на клонировании"
# Safe reasons for the teacher by error code: no contents, URLs or service details.
ERROR_REASONS = {
    "unavailable": "Детектор недоступен",
    "model_unavailable": "Модель детектора ещё загружается или недоступна",
    "inference_failed": "Ошибка расчёта в модели детектора",
    "too_large": "Материал слишком большой для модели детектора",
    "invalid_response": "Детектор вернул некорректный результат",
    "invalid_probability": "Детектор вернул вероятность вне диапазона 0–1",
    "snapshot_unreadable": "Не удалось прочитать сохранённый снимок работы",
    "document_unavailable": "Не удалось получить текст документа из сервиса разбора",
    "storage_unavailable": "Хранилище файлов недоступно",
    "input_missing": "Сохранённый вход работы не найден",
    "lease_expired": "Расчёт прервался: обработчик перезапустился",
}
CONFIG_REASON = "Ошибка конфигурации детектора"
TRUNCATION_REASONS = {"max_chars": "лимит символов", "max_windows": "лимит окон"}


def canonical_json(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def fingerprint(payload: dict[str, Any]) -> str:
    """sha256 of the canonical JSON of the exact detector request body."""
    return hashlib.sha256(canonical_json(payload)).hexdigest()


def input_key(digest: str) -> str:
    return f"{INPUT_PREFIX}/{digest}.json"


def is_enabled(kind: AiDetectionKind, settings: Settings) -> bool:
    if kind is AiDetectionKind.CODE:
        return settings.ai_detection_code_enabled
    return settings.ai_detection_text_enabled


def code_limits(settings: Settings) -> CodeLimits:
    return CodeLimits(
        archive=archive_limits(settings),
        max_entries=MAX_FILES,
        max_file_bytes=MAX_FILE_BYTES,
        max_files=settings.ai_detection_max_code_files,
        max_bytes=settings.ai_detection_max_code_mb * MB,
    )


def _sentence(parts: list[str]) -> str | None:
    if not parts:
        return None
    text = "; ".join(parts)
    return text[0].upper() + text[1:]


def code_partial_reason(prepared: PreparedCode) -> str | None:
    parts: list[str] = []
    limiting = prepared.limiting
    if UNSUPPORTED_LANGUAGE in limiting:
        langs = ", ".join(f"{name} — {count}" for name, count in sorted(prepared.unsupported_languages.items()))
        parts.append(f"не проверены исходники на неподдерживаемых языках ({langs})")
    if READ_LIMIT in limiting:
        parts.append(f"сработал лимит чтения архива, не прочитано файлов: {limiting[READ_LIMIT]}")
    if VOLUME_LIMIT in limiting:
        parts.append(f"сработал лимит объёма для модели, не отправлено файлов: {limiting[VOLUME_LIMIT]}")
    return _sentence(parts)


def text_partial_reason(
    source_truncated: bool, model_truncated: bool, share: float | None, why: str | None
) -> str | None:
    parts: list[str] = []
    if source_truncated:
        parts.append("сервис разбора документов обрезал текст, полный объём документа неизвестен")
    if model_truncated:
        limit = TRUNCATION_REASONS.get(why or "", "лимит модели")
        processed = f"{round((share or 0) * 100)} % " if share is not None else ""
        parts.append(f"модель обработала {processed}текста: сработал {limit}")
    return _sentence(parts)


@dataclass(slots=True)
class Outcome:
    """What a run decided. ``retry_code`` — a transient failure that may succeed with the same input."""

    status: AiDetectionStatus
    reason: str | None = None
    probability: object = None
    coverage: dict[str, Any] = field(default_factory=dict)
    model_id: str | None = None
    model_revision: str | None = None
    algorithm_version: str | None = None
    input_fingerprint: str | None = None
    input_object_key: str | None = None
    source_sha256: str | None = None
    retry_code: str | None = None


@dataclass(slots=True)
class Claim:
    detection: AiDetection
    attempt: SubmissionAttempt
    submission: Submission
    generation: int


class AiDetectionScheduler:
    """Creates the row and queues the calculation when the input of an attempt becomes available."""

    def __init__(
        self, uow: UnitOfWork, tasks: TaskQueue, events: EventPublisher, clock: Clock, settings: Settings
    ) -> None:
        self._uow = uow
        self._tasks = tasks
        self._events = events
        self._clock = clock
        self._settings = settings

    def register(self, attempt: SubmissionAttempt) -> bool:
        """In the submission transaction. Returns ``True`` if the task must be queued after the commit."""
        kind = rules.kind_for(attempt.kind)
        detection = AiDetection(attempt_id=attempt.id, assignment_version_id=attempt.assignment_version_id, kind=kind)
        now = self._clock.now()
        if kind is None:
            rules.finish_without_percent(detection, AiDetectionStatus.NOT_APPLICABLE, NOT_APPLICABLE_REASON, now)
        elif not is_enabled(kind, self._settings):
            rules.finish_without_percent(detection, AiDetectionStatus.DISABLED, DISABLED_REASON, now)
        elif kind is AiDetectionKind.TEXT and attempt.file_id is not None:
            detection.next_attempt_at = now  # the document is already stored
        # GitHub: ``pending`` without ``next_attempt_at`` until the pipeline saves the snapshot.
        self._uow.ai_detections.add(detection)
        return detection.status is AiDetectionStatus.PENDING and detection.next_attempt_at is not None

    async def enqueue(self, attempt_id: uuid.UUID) -> None:
        await self._tasks.enqueue(DETECT_AI_GENERATION, attempt_id=str(attempt_id))

    async def snapshot_saved(self, attempt: SubmissionAttempt, submission: Submission) -> None:
        """The pipeline stored ``archive_file_id`` and ``commit_sha`` (first deploy or a redeploy)."""
        kind = rules.kind_for(attempt.kind)
        if kind is not AiDetectionKind.CODE or attempt.archive_file_id is None:
            return
        detection = await self._uow.ai_detections.get_for_attempt(attempt.id, lock=True)
        if detection is None:
            detection = AiDetection(
                attempt_id=attempt.id, assignment_version_id=attempt.assignment_version_id, kind=kind
            )
            self._uow.ai_detections.add(detection)
        now = self._clock.now()
        detection.commit_sha = attempt.commit_sha
        if not is_enabled(kind, self._settings):
            rules.finish_without_percent(detection, AiDetectionStatus.DISABLED, DISABLED_REASON, now)
            await self._uow.commit()
            return
        rules.reset_for_input(detection, now)
        await self._uow.commit()
        await self.enqueue(attempt.id)
        await notify_submission(self._events, submission, EVENT, {"status": detection.status.value}, teacher_only=True)
        logger.info("ai_detection_queued", attempt_id=str(attempt.id), generation=detection.generation)

    async def snapshot_missing(self, attempt: SubmissionAttempt) -> None:
        """The deploy failed before a snapshot existed: show a failure instead of an endless «Проверяем»."""
        if attempt.archive_file_id is not None:
            return
        detection = await self._uow.ai_detections.get_for_attempt(attempt.id, lock=True)
        if detection is None or detection.status is not AiDetectionStatus.PENDING or detection.next_attempt_at:
            return
        rules.finish_without_percent(detection, AiDetectionStatus.FAILED, NO_SNAPSHOT_REASON, self._clock.now())
        await self._uow.commit()


class AiDetectionService:
    def __init__(
        self,
        uow: UnitOfWork,
        detector: DetectorClient,
        storage: FileStorage,
        agents: AgentClient,
        files: FileService,
        scheduler: AiDetectionScheduler,
        events: EventPublisher,
        clock: Clock,
        settings: Settings,
    ) -> None:
        self._uow = uow
        self._detector = detector
        self._storage = storage
        self._agents = agents
        self._files = files
        self._scheduler = scheduler
        self._events = events
        self._clock = clock
        self._settings = settings

    @property
    def _lease(self) -> timedelta:
        return timedelta(seconds=self._settings.ai_detection_lease_s)

    # --- task ----------------------------------------------------------------------------------

    async def run(self, attempt_id: uuid.UUID) -> AiDetectionStatus | None:
        """Task ``detect_ai_generation``. Returns the written status, ``None`` if nothing was written."""
        claim = await self._claim(attempt_id)
        if claim is None:
            return None
        structlog.contextvars.bind_contextvars(attempt_id=str(attempt_id))
        kind = claim.detection.kind
        assert kind is not None
        try:
            if kind is AiDetectionKind.CODE:
                outcome = await self._run_code(claim)
            else:
                outcome = await self._run_text(claim)
        except DetectorError as exc:
            outcome = self._error_outcome(exc.code, retryable=exc.retryable)
        except Exception as exc:
            logger.exception("ai_detection_crashed", error_type=type(exc).__name__)
            outcome = self._error_outcome("inference_failed", retryable=True)
        return await self._write(claim, outcome)

    async def sweep(self) -> int:
        """Scheduled: queue due retries and calculations whose worker died."""
        now = self._clock.now()
        due = await self._uow.ai_detections.list_due(now, now - self._lease, limit=100)
        await self._uow.rollback()
        for attempt_id in due:
            await self._scheduler.enqueue(attempt_id)
        return len(due)

    # --- teacher -------------------------------------------------------------------------------

    async def rerun(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> AiDetectionStatus:
        """Re-run on the saved input of the current attempt, without a new submission. Idempotent."""
        submission, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        kind = rules.kind_for(attempt.kind)
        if kind is None:
            raise ConflictError("ai_detection.not_applicable", NOT_APPLICABLE_REASON)
        if not is_enabled(kind, self._settings):
            raise ConflictError("ai_detection.disabled", DISABLED_REASON)
        if (kind is AiDetectionKind.CODE and attempt.archive_file_id is None) or (
            kind is AiDetectionKind.TEXT and attempt.file_id is None
        ):
            raise ConflictError("ai_detection.input_missing", "Вход для расчёта ещё не сохранён")
        detection = await self._uow.ai_detections.get_for_attempt(attempt.id, lock=True)
        if detection is None:  # a work submitted before the detector existed
            detection = AiDetection(
                attempt_id=attempt.id, assignment_version_id=attempt.assignment_version_id, kind=kind
            )
            self._uow.ai_detections.add(detection)
        now = self._clock.now()
        if detection.status is AiDetectionStatus.RUNNING and not rules.can_claim(detection, now, self._lease):
            await self._uow.rollback()
            return AiDetectionStatus.RUNNING
        if detection.status is AiDetectionStatus.PENDING and detection.next_attempt_at is not None:
            detection.next_attempt_at = min(detection.next_attempt_at, now)  # hurry a scheduled retry
        else:
            rules.reset_for_input(detection, now)
            detection.commit_sha = attempt.commit_sha
        await self._uow.commit()
        await self._scheduler.enqueue(attempt.id)
        await notify_submission(self._events, submission, EVENT, {"status": detection.status.value}, teacher_only=True)
        logger.info("ai_detection_rerun_requested", attempt_id=str(attempt.id), generation=detection.generation)
        return detection.status

    async def prepared_input(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> AiDetectionInputDTO:
        """The exact detector request of the current attempt (for audit and an independent reference run)."""
        _, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        detection = await self._uow.ai_detections.get_for_attempt(attempt.id)
        if detection is None or detection.input_object_key is None or detection.input_fingerprint is None:
            raise NotFoundError("ai_detection.input.not_found", "Подготовленный вход ещё не сохранён")
        stored = json.loads(await self._storage.get(self._settings.s3_bucket_submissions, detection.input_object_key))
        return AiDetectionInputDTO(
            fingerprint=str(stored["fingerprint"]),
            algorithm_version=str(stored["algorithm_version"]),
            payload=dict(stored["payload"]),
        )

    # --- internals -----------------------------------------------------------------------------

    async def _claim(self, attempt_id: uuid.UUID) -> Claim | None:
        detection = await self._uow.ai_detections.get_for_attempt(attempt_id, lock=True)
        now = self._clock.now()
        if detection is None or not rules.can_claim(detection, now, self._lease):
            await self._uow.rollback()
            return None
        attempt = await self._uow.attempts.get(attempt_id)
        submission = await self._uow.submissions.get(attempt.submission_id) if attempt else None
        if attempt is None or submission is None:
            await self._uow.rollback()
            return None
        final: tuple[AiDetectionStatus, str] | None = None
        if detection.kind is None:
            final = (AiDetectionStatus.NOT_APPLICABLE, NOT_APPLICABLE_REASON)
        elif not is_enabled(detection.kind, self._settings):
            final = (AiDetectionStatus.DISABLED, DISABLED_REASON)
        elif submission.current_attempt_id != attempt.id:
            final = (AiDetectionStatus.NOT_APPLICABLE, SUPERSEDED_REASON)
        elif detection.attempts >= self._settings.ai_detection_max_attempts:  # died while running, retries used
            final = (AiDetectionStatus.FAILED, detection.reason or ERROR_REASONS["lease_expired"])
        if final is not None:
            rules.finish_without_percent(detection, final[0], final[1], now)
            await self._uow.commit()
            await self._notify(submission, detection)
            return None
        detection.status = AiDetectionStatus.RUNNING
        detection.started_at = now
        detection.next_attempt_at = None
        detection.attempts += 1
        generation = detection.generation
        await self._uow.commit()
        logger.info("ai_detection_started", attempt_id=str(attempt.id), try_number=detection.attempts)
        return Claim(detection=detection, attempt=attempt, submission=submission, generation=generation)

    async def _write(self, claim: Claim, outcome: Outcome) -> AiDetectionStatus | None:
        attempt_id = claim.attempt.id
        detection = await self._uow.ai_detections.get_for_attempt(attempt_id, lock=True)
        if (
            detection is None
            or detection.generation != claim.generation
            or detection.status is not AiDetectionStatus.RUNNING
        ):
            # Rollback expires loaded entities: nothing of the claim is touched afterwards.
            await self._uow.rollback()
            logger.info("ai_detection_stale_result_dropped", attempt_id=str(attempt_id))
            return None
        now = self._clock.now()
        if outcome.input_fingerprint is not None:
            detection.input_fingerprint = outcome.input_fingerprint
            detection.input_object_key = outcome.input_object_key
            detection.source_sha256 = outcome.source_sha256
        if outcome.coverage:
            detection.coverage = outcome.coverage
        detection.commit_sha = claim.attempt.commit_sha
        detection.assignment_version_id = claim.attempt.assignment_version_id
        if outcome.retry_code is not None:
            if detection.attempts < self._settings.ai_detection_max_attempts:
                detection.status = AiDetectionStatus.PENDING
                detection.reason = outcome.reason
                detection.next_attempt_at = now + rules.retry_delay(
                    detection.attempts, self._settings.ai_detection_retry_base_s
                )
                await self._uow.commit()
                logger.info("ai_detection_retry_scheduled", attempts=detection.attempts, code=outcome.retry_code)
                return detection.status
            outcome.status = AiDetectionStatus.FAILED
        detection.algorithm_version = outcome.algorithm_version
        detection.model_id = outcome.model_id
        detection.model_revision = outcome.model_revision
        if outcome.status.has_percent:
            try:
                rules.finish_with_probability(detection, outcome.probability, partial_reason=outcome.reason, now=now)
            except rules.InvalidProbabilityError:
                rules.finish_without_percent(
                    detection, AiDetectionStatus.FAILED, ERROR_REASONS["invalid_probability"], now
                )
        else:
            rules.finish_without_percent(detection, outcome.status, outcome.reason, now)
        await self._uow.commit()
        logger.info("ai_detection_finished", status=detection.status.value, percent=detection.percent)
        await self._notify(claim.submission, detection)
        return detection.status

    async def _notify(self, submission: Submission, detection: AiDetection) -> None:
        await notify_submission(self._events, submission, EVENT, {"status": detection.status.value}, teacher_only=True)

    def _error_outcome(self, code: str, *, retryable: bool) -> Outcome:
        reason = ERROR_REASONS.get(code, CONFIG_REASON)
        if code == "empty_input":
            return Outcome(status=AiDetectionStatus.INSUFFICIENT_DATA, reason="Модели нечего проверять")
        return Outcome(status=AiDetectionStatus.FAILED, reason=reason, retry_code=code if retryable else None)

    def _with_error(self, base: Outcome, exc: DetectorError) -> Outcome:
        """A detector error keeps the prepared input and coverage, so the teacher sees what was sent."""
        error = self._error_outcome(exc.code, retryable=exc.retryable)
        base.status, base.reason, base.retry_code = error.status, error.reason, error.retry_code
        return base

    async def _read(self, file_id: uuid.UUID | None) -> tuple[bytes, str] | None:
        stored = await self._uow.files.get(file_id) if file_id else None
        if stored is None:
            return None
        try:
            return await self._storage.get(stored.bucket, stored.object_key), stored.sha256
        except Exception as exc:
            raise DetectorError("storage_unavailable", retryable=True) from exc

    async def _save_input(
        self, kind: AiDetectionKind, payload: dict[str, Any], preparation: dict[str, Any], source: dict[str, Any]
    ) -> tuple[str, str]:
        digest = fingerprint(payload)
        key = input_key(digest)
        document = {
            "fingerprint": digest,
            "algorithm_version": PREP_VERSION[kind],
            "kind": kind.value,
            "payload": payload,
            "preparation": preparation,
            "source": source,
        }
        try:
            await self._storage.put(
                self._settings.s3_bucket_submissions, key, canonical_json(document), "application/json"
            )
        except Exception as exc:
            raise DetectorError("storage_unavailable", retryable=True) from exc
        return digest, key

    def _source(self, claim: Claim, sha256: str) -> dict[str, Any]:
        return {
            "attempt_id": str(claim.attempt.id),
            "assignment_version_id": str(claim.attempt.assignment_version_id),
            "submission_format": claim.attempt.kind.value,
            "commit_sha": claim.attempt.commit_sha,
            "sha256": sha256,
        }

    async def _run_code(self, claim: Claim) -> Outcome:
        snapshot = await self._read(claim.attempt.archive_file_id)
        if snapshot is None:
            return Outcome(status=AiDetectionStatus.FAILED, reason=ERROR_REASONS["input_missing"])
        data, sha256 = snapshot
        template = read_template(await self._template(claim.attempt), code_limits(self._settings))
        try:
            prepared = prepare_code(data, template, code_limits(self._settings))
        except SnapshotUnreadableError:
            return Outcome(status=AiDetectionStatus.FAILED, reason=ERROR_REASONS["snapshot_unreadable"])
        coverage: dict[str, Any] = {"kind": "code", **prepared.coverage()}
        digest, key = await self._save_input(
            AiDetectionKind.CODE, prepared.payload(), prepared.coverage(), self._source(claim, sha256)
        )
        base = Outcome(
            status=AiDetectionStatus.INSUFFICIENT_DATA,
            coverage=coverage,
            algorithm_version=PREP_VERSION[AiDetectionKind.CODE],
            input_fingerprint=digest,
            input_object_key=key,
            source_sha256=sha256,
        )
        if not prepared.files:
            if prepared.supported_candidates:
                base.reason = "Только стартовый код из шаблона задания: добавленного кода нет"
            elif prepared.unsupported_languages:
                langs = ", ".join(sorted(prepared.unsupported_languages))
                base.status = AiDetectionStatus.UNSUPPORTED_LANGUAGE
                base.reason = f"Исходники только на неподдерживаемых языках: {langs}"
            elif any(prepared.excluded.get(r) for r in LIMITING_REASONS):
                base.reason = "Все исходники превысили лимит чтения архива"
            else:
                base.reason = "В репозитории нет исходников на Python, Java или C++"
            return base
        try:
            result = await self._detector.detect_code(prepared.files)
        except DetectorError as exc:
            return self._with_error(base, exc)
        coverage.update(
            tokens=result.tokens,
            windows=result.windows,
            files=[
                {
                    "path": f.path,
                    "language": f.language,
                    "tokens": f.tokens,
                    "windows": f.windows,
                    "probability": f.probability,
                }
                for f in result.files
            ],
        )
        base.status = AiDetectionStatus.DONE
        base.reason = code_partial_reason(prepared)
        base.probability = result.probability
        base.model_id, base.model_revision = result.model_id, result.revision
        base.algorithm_version = f"{PREP_VERSION[AiDetectionKind.CODE]}+{result.algorithm_version}"
        return base

    async def _template(self, attempt: SubmissionAttempt) -> bytes | None:
        """Starter code of the attempt's own assignment version, normalized like on upload."""
        version = await self._uow.versions.get(attempt.assignment_version_id)
        if version is None or version.template_file_id is None:
            return None
        raw = await self._read(version.template_file_id)
        if raw is None:
            return None
        try:
            normalized, _ = normalize_archive(raw[0], archive_limits(self._settings))
        except ValidationError:
            return None
        return normalized

    async def _document_text(self, file_id: uuid.UUID) -> tuple[str, bool] | None:
        stored = await self._uow.files.get(file_id)
        if stored is None:
            return None
        try:
            inspection = await self._agents.inspect_document(await self._files.agent_link(stored))
        except Exception as exc:
            logger.warning("ai_detection_document_unavailable", error_type=type(exc).__name__)
            raise DetectorError("document_unavailable", retryable=True) from exc
        return inspection.text, inspection.text_truncated

    async def _run_text(self, claim: Claim) -> Outcome:
        stored = await self._uow.files.get(claim.attempt.file_id) if claim.attempt.file_id else None
        document = await self._document_text(stored.id) if stored else None
        if stored is None or document is None:
            return Outcome(status=AiDetectionStatus.FAILED, reason=ERROR_REASONS["input_missing"])
        text, truncated = document
        version = await self._uow.versions.get(claim.attempt.assignment_version_id)
        methodology: str | None = None
        if version is not None and version.methodology_file_id is not None:
            found = await self._document_text(version.methodology_file_id)
            methodology = found[0] if found else None
        prepared: PreparedText = prepare_text(text, source_truncated=truncated, methodology=methodology)
        coverage: dict[str, Any] = {"kind": "text", **prepared.coverage()}
        digest, key = await self._save_input(
            AiDetectionKind.TEXT, prepared.payload(), prepared.coverage(), self._source(claim, stored.sha256)
        )
        base = Outcome(
            status=AiDetectionStatus.INSUFFICIENT_DATA,
            coverage=coverage,
            algorithm_version=PREP_VERSION[AiDetectionKind.TEXT],
            input_fingerprint=digest,
            input_object_key=key,
            source_sha256=stored.sha256,
        )
        minimum = self._settings.ai_detection_min_text_letters
        if letters(prepared.text) < minimum:
            if prepared.extracted_chars == 0 or letters(text) < minimum:
                base.reason = "В документе нет извлекаемого текста — возможно, это скан"
            else:
                base.reason = "После исключения текста методички и блоков кода не осталось материала"
            return base
        if not is_russian(prepared.text):
            base.status = AiDetectionStatus.UNSUPPORTED_LANGUAGE
            base.reason = "Текст не на русском языке: модель проверяет только русский текст"
            return base
        try:
            result = await self._detector.detect_text(prepared.text)
        except DetectorError as exc:
            return self._with_error(base, exc)
        share = result.chars_used / result.chars_in if result.chars_in > 0 else None
        coverage.update(
            chars_in=result.chars_in,
            processed_chars=result.chars_used,
            processed_share=share,
            tokens_total=result.tokens_total,
            tokens_used=result.tokens_used,
            windows=result.windows,
            model_truncated=result.truncated,
            truncation_reason=result.truncation_reason,
        )
        base.status = AiDetectionStatus.DONE
        base.reason = text_partial_reason(truncated, result.truncated, share, result.truncation_reason)
        base.probability = result.probability
        base.model_id, base.model_revision = result.model_id, result.revision
        base.algorithm_version = f"{PREP_VERSION[AiDetectionKind.TEXT]}+{result.algorithm_version}"
        return base
