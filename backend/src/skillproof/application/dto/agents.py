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
    # Chat only: ``running`` — the project is up; ``stopped`` — the agent launches it with ``app_deploy``.
    status: str | None = None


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
    submission_format: str = "github"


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
class ProfileRequirement:
    id: str
    text: str
    check_hint: str | None
    sources: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class ProfileUpdateInput:
    """Publication context for the agents' background profile update (docs/agents/prd.md, section 8)."""

    teacher_id: uuid.UUID
    discipline_id: uuid.UUID
    assignment_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    session_id: str | None
    requirements: list[ProfileRequirement]


@dataclass(frozen=True, slots=True)
class PreferenceConfirmationData:
    assignment_id: str
    discipline_id: str
    version_id: str
    version_number: int
    message_count: int


@dataclass(frozen=True, slots=True)
class PreferenceData:
    id: str
    scope: str
    discipline_id: str | None
    kind: str
    statement: str
    applies_when: str
    action: str
    state: str
    state_reason: str | None
    version: int
    edited_by_teacher: bool
    confirmations: list[PreferenceConfirmationData]
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class DocumentInspection:
    page_count: int | None
    text: str
    outline: list[dict[str, Any]] = field(default_factory=list)
    # The agent service cut the text to its limit (and appended a truncation note): the full size is unknown.
    text_truncated: bool = False
