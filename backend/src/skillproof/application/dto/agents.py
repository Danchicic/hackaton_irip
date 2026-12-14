"""Data exchanged with the agent service (docs/agents/prd.md, section 8)."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from skillproof.domain.reviews.entities import RunStatus


@dataclass(frozen=True, slots=True)
class AgentEvent:
    """One SSE event: ``run_started``, ``step``, ``message_delta``, ``draft``, ``message_completed``,
    ``run_finished`` or ``error``."""

    type: str
    data: dict[str, Any]


@dataclass(frozen=True, slots=True)
class FileLink:
    url: str
    sha256: str
    content_type: str
    original_name: str


@dataclass(frozen=True, slots=True)
class SandboxAccess:
    gateway_url: str
    token: str
    workdir: str


@dataclass(frozen=True, slots=True)
class DraftSnapshot:
    requirements: list[dict[str, Any]]
    questions: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class AssignmentChatInput:
    teacher_id: uuid.UUID
    discipline_id: uuid.UUID
    assignment_version_id: uuid.UUID
    text: str
    submission_format: str
    use_methodology: bool
    use_memory: bool
    draft: DraftSnapshot
    methodology: FileLink | None


@dataclass(frozen=True, slots=True)
class QuestionsGenerateInput:
    teacher_id: uuid.UUID
    discipline_id: uuid.UUID
    assignment_version_id: uuid.UUID
    kind: str
    count: int
    submission_format: str
    draft: DraftSnapshot
    methodology: FileLink | None


@dataclass(frozen=True, slots=True)
class ReviewInput:
    attempt_id: uuid.UUID
    assignment_version_id: uuid.UUID
    submission_format: str
    feedback_mode: str
    requirements: list[dict[str, Any]]
    scenarios: list[dict[str, Any]]
    repo_url: str | None = None
    commit_sha: str | None = None
    sandbox: SandboxAccess | None = None
    document: FileLink | None = None
    similarity: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class SubmissionChatInput:
    attempt_id: uuid.UUID
    text: str
    sandbox: SandboxAccess | None = None
    document: FileLink | None = None


@dataclass(frozen=True, slots=True)
class AgentRunState:
    run_id: str
    status: RunStatus
    result: dict[str, Any] | None = None
    partial_reason: str | None = None
    error: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class AgentChatMessage:
    id: str
    role: str
    text: str
    created_at: datetime
    run_id: str | None = None
    run_status: str | None = None
    steps: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    draft: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class MemoryRuleData:
    id: str
    teacher_id: uuid.UUID
    discipline_id: uuid.UUID
    text: str
    source_ref: str | None = None


@dataclass(frozen=True, slots=True)
class DocumentInspection:
    page_count: int | None
    text: str
    outline: list[dict[str, Any]] = field(default_factory=list)
