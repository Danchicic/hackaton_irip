"""Probability of AI generation of the current attempt (docs/specs/irip-final/04-ai-detection.md).

One row per attempt. The number is a signal for the teacher only: it never changes requirement checks,
the attempt status, the grade or publication.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from skillproof.domain.common.ids import new_id


class AiDetectionStatus(StrEnum):
    PENDING = "pending"  # waiting for the input (GitHub snapshot) or for the next retry
    RUNNING = "running"
    DONE = "done"
    PARTIAL = "partial"  # a percent over the processed material; part of it was not checked
    INSUFFICIENT_DATA = "insufficient_data"
    UNSUPPORTED_LANGUAGE = "unsupported_language"
    NOT_APPLICABLE = "not_applicable"  # ZIP from disk, or the attempt was replaced before the check
    DISABLED = "disabled"
    FAILED = "failed"

    @property
    def has_percent(self) -> bool:
        return self in {AiDetectionStatus.DONE, AiDetectionStatus.PARTIAL}

    @property
    def is_active(self) -> bool:
        return self in {AiDetectionStatus.PENDING, AiDetectionStatus.RUNNING}


class AiDetectionKind(StrEnum):
    CODE = "code"  # GitHub snapshot → CodeGenDetect-CodeBert
    TEXT = "text"  # PDF/DOCX/TXT report → Russian AI Text Detector ModernBERT


@dataclass(eq=False, kw_only=True)
class AiDetection:
    attempt_id: uuid.UUID
    assignment_version_id: uuid.UUID
    kind: AiDetectionKind | None  # ``None`` — no detector for this format (``archive``)
    status: AiDetectionStatus = AiDetectionStatus.PENDING
    probability: float | None = None  # raw model output 0..1, never rounded
    percent: int | None = None  # computed once from ``probability``; only for done/partial
    model_id: str | None = None
    model_revision: str | None = None
    algorithm_version: str | None = None  # preparation + aggregation (SkillProof and detector)
    input_fingerprint: str | None = None  # sha256 of the canonical prepared input
    input_object_key: str | None = None  # prepared input JSON in internal storage
    source_sha256: str | None = None  # stored snapshot or document the input was prepared from
    commit_sha: str | None = None
    coverage: dict[str, Any] = field(default_factory=dict)
    reason: str | None = None  # safe for the teacher: no file contents, URLs or secrets
    attempts: int = 0
    generation: int = 0  # bumped whenever the input or the request changes; guards stale writes
    next_attempt_at: datetime | None = None  # ``None`` with ``pending`` — the input is not ready yet
    started_at: datetime | None = None
    checked_at: datetime | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None
