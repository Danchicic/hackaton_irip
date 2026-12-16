"""Detector exchange and AI-generation results for the teacher's screens."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from skillproof.domain.detection.entities import AiDetectionKind, AiDetectionStatus

CodeLanguage = Literal["python", "java", "cpp"]


@dataclass(frozen=True, slots=True)
class CodeFileInput:
    path: str
    language: CodeLanguage
    content: str


@dataclass(frozen=True, slots=True)
class DetectorFileResult:
    path: str
    language: str
    tokens: int
    windows: int
    probability: float


@dataclass(frozen=True, slots=True)
class CodeDetectionResult:
    probability: float
    model_id: str
    revision: str
    algorithm_version: str
    tokens: int
    windows: int
    files: list[DetectorFileResult] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class TextDetectionResult:
    probability: float
    model_id: str
    revision: str
    algorithm_version: str
    chars_in: int
    chars_used: int
    tokens_total: int
    tokens_used: int
    windows: int
    truncated: bool
    truncation_reason: str | None


@dataclass(frozen=True, slots=True)
class DetectorHealth:
    status: str  # ready | loading | error | disabled
    model_id: str | None = None
    revision: str | None = None
    algorithm_version: str | None = None
    reason: str | None = None


# --- teacher read side ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AiDetectionLanguageCount:
    language: str
    files: int


@dataclass(frozen=True, slots=True)
class AiDetectionExclusion:
    reason: str
    count: int
    examples: list[str]


@dataclass(frozen=True, slots=True)
class AiDetectionCodeCoverage:
    files_checked: int
    languages: list[AiDetectionLanguageCount]
    tokens: int | None
    windows: int | None
    excluded: list[AiDetectionExclusion]
    unsupported_languages: list[str]
    template_applied: bool


@dataclass(frozen=True, slots=True)
class AiDetectionTextCoverage:
    extracted_chars: int
    sent_chars: int
    processed_chars: int | None
    processed_share: float | None
    source_truncated: bool
    model_truncated: bool
    truncation_reason: str | None
    excluded_methodology_chars: int
    excluded_code_chars: int
    methodology_applied: bool


@dataclass(frozen=True, slots=True)
class AiDetectionCoverage:
    code: AiDetectionCodeCoverage | None = None
    text: AiDetectionTextCoverage | None = None


@dataclass(frozen=True, slots=True)
class AiDetectionDTO:
    status: AiDetectionStatus | Literal["not_checked"]
    kind: AiDetectionKind | None
    percent: int | None
    probability: float | None
    model_id: str | None
    model_revision: str | None
    algorithm_version: str | None
    input_fingerprint: str | None
    commit_sha: str | None
    coverage: AiDetectionCoverage | None
    reason: str | None
    attempts: int
    checked_at: datetime | None
    can_rerun: bool


@dataclass(frozen=True, slots=True)
class AiDetectionInputDTO:
    fingerprint: str
    algorithm_version: str
    payload: dict[str, Any]
