"""Stored detection row → what the teacher's card shows (coverage without per-file probabilities)."""

from datetime import datetime
from typing import Any, Final, Literal

from skillproof.application.dto.detection import (
    AiDetectionCodeCoverage,
    AiDetectionCoverage,
    AiDetectionDTO,
    AiDetectionExclusion,
    AiDetectionLanguageCount,
    AiDetectionTextCoverage,
)
from skillproof.config import Settings
from skillproof.domain.assignments.entities import SubmissionFormat
from skillproof.domain.detection import rules
from skillproof.domain.detection.entities import AiDetectionKind, AiDetectionStatus

NOT_CHECKED: Final[Literal["not_checked"]] = "not_checked"


def _int(value: Any) -> int | None:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def coverage_view(kind: AiDetectionKind | None, coverage: dict[str, Any] | None) -> AiDetectionCoverage | None:
    if not coverage or kind is None:
        return None
    if kind is AiDetectionKind.CODE:
        excluded = coverage.get("excluded") or {}
        return AiDetectionCoverage(
            code=AiDetectionCodeCoverage(
                files_checked=int(coverage.get("files_checked") or 0),
                languages=[
                    AiDetectionLanguageCount(language=str(name), files=int(count))
                    for name, count in sorted((coverage.get("languages") or {}).items())
                ],
                tokens=_int(coverage.get("tokens")),
                windows=_int(coverage.get("windows")),
                excluded=[
                    AiDetectionExclusion(
                        reason=str(reason),
                        count=int(item.get("count") or 0),
                        examples=[str(p) for p in item.get("examples") or []],
                    )
                    for reason, item in sorted(excluded.items())
                ],
                unsupported_languages=[
                    f"{name} ({count})" for name, count in sorted((coverage.get("unsupported_languages") or {}).items())
                ],
                template_applied=bool(coverage.get("template_applied")),
            )
        )
    share = coverage.get("processed_share")
    return AiDetectionCoverage(
        text=AiDetectionTextCoverage(
            extracted_chars=int(coverage.get("extracted_chars") or 0),
            sent_chars=int(coverage.get("sent_chars") or 0),
            processed_chars=_int(coverage.get("processed_chars")),
            processed_share=float(share) if isinstance(share, int | float) else None,
            source_truncated=bool(coverage.get("source_truncated")),
            model_truncated=bool(coverage.get("model_truncated")),
            truncation_reason=coverage.get("truncation_reason"),
            excluded_methodology_chars=int(coverage.get("excluded_methodology_chars") or 0),
            excluded_code_chars=int(coverage.get("excluded_code_chars") or 0),
            methodology_applied=bool(coverage.get("methodology_applied")),
        )
    )


def _enabled(kind: AiDetectionKind | None, settings: Settings) -> bool:
    if kind is AiDetectionKind.CODE:
        return settings.ai_detection_code_enabled
    if kind is AiDetectionKind.TEXT:
        return settings.ai_detection_text_enabled
    return False


def detection_view(
    row: Any | None,
    *,
    submission_format: SubmissionFormat,
    has_input: bool,
    settings: Settings,
) -> AiDetectionDTO:
    """``row`` — a row of ``ai_detections`` or ``None`` (works submitted before the detector existed)."""
    if row is None:
        kind = rules.kind_for(submission_format)
        return AiDetectionDTO(
            status=NOT_CHECKED,
            kind=kind,
            percent=None,
            probability=None,
            model_id=None,
            model_revision=None,
            algorithm_version=None,
            input_fingerprint=None,
            commit_sha=None,
            coverage=None,
            reason=None,
            attempts=0,
            checked_at=None,
            can_rerun=_enabled(kind, settings) and has_input,
        )
    status = AiDetectionStatus(row.status)
    kind = AiDetectionKind(row.kind) if row.kind else None
    waiting_input = status is AiDetectionStatus.PENDING and row.next_attempt_at is None
    checked_at: datetime | None = row.checked_at
    return AiDetectionDTO(
        status=status,
        kind=kind,
        percent=row.percent if status.has_percent else None,
        probability=row.probability if status.has_percent else None,
        model_id=row.model_id,
        model_revision=row.model_revision,
        algorithm_version=row.algorithm_version,
        input_fingerprint=row.input_fingerprint,
        commit_sha=row.commit_sha,
        coverage=coverage_view(kind, row.coverage),
        reason=row.reason,
        attempts=int(row.attempts or 0),
        checked_at=checked_at,
        can_rerun=_enabled(kind, settings)
        and has_input
        and status is not AiDetectionStatus.RUNNING
        and not waiting_input,
    )
