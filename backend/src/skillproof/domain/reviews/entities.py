import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from skillproof.domain.common.ids import new_id


class RunStatus(StrEnum):
    """Five agent run states (docs/agents/architecture.md)."""

    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"

    @property
    def is_terminal(self) -> bool:
        return self in {RunStatus.COMPLETED, RunStatus.PARTIAL, RunStatus.FAILED}


class RequirementResultStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_CHECKED = "not_checked"


class SimilarityLevel(StrEnum):
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"


class ChatKind(StrEnum):
    ASSIGNMENT_DRAFT = "assignment_draft"
    SUBMISSION = "submission"


class AgentRequestKind(StrEnum):
    ASSIGNMENT_CHAT = "assignment_chat"
    ASSIGNMENT_QUESTIONS = "assignment_questions"
    SUBMISSION_CHAT = "submission_chat"
    INDIVIDUAL_QUESTIONS = "individual_questions"


@dataclass(eq=False, kw_only=True)
class ReviewRun:
    attempt_id: uuid.UUID
    number: int
    idempotency_key: str
    status: RunStatus = RunStatus.QUEUED
    agent_run_id: str | None = None
    requirements_passed: int | None = None
    requirements_total: int | None = None
    report: dict[str, Any] | None = None
    teacher_summary: str | None = None
    partial_reason: str | None = None
    error: str | None = None
    finished_at: datetime | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class RequirementResult:
    review_run_id: uuid.UUID
    requirement_id: uuid.UUID
    status: RequirementResultStatus
    explanation: str | None = None
    evidence: list[dict[str, Any]] = field(default_factory=list)
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class IndividualQuestion:
    attempt_id: uuid.UUID
    text: str
    basis: str | None = None
    reference_answer: str | None = None
    visible_to_student: bool = False
    review_run_id: uuid.UUID | None = None
    agent_request_id: uuid.UUID | None = None
    edited_at: datetime | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class StudentFeedbackItem:
    attempt_id: uuid.UUID
    text: str
    requirement_id: uuid.UUID | None = None
    review_run_id: uuid.UUID | None = None
    visible_to_student: bool = False
    edited_at: datetime | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class Grade:
    attempt_id: uuid.UUID
    value: int
    graded_by: uuid.UUID
    graded_at: datetime
    comment: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class SimilarityResult:
    attempt_id: uuid.UUID
    score: float
    matches: list[dict[str, Any]] = field(default_factory=list)
    excluded_template: bool = False
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class AgentChat:
    kind: ChatKind
    assignment_version_id: uuid.UUID | None = None
    attempt_id: uuid.UUID | None = None
    agent_session_id: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class AgentRequest:
    kind: AgentRequestKind
    idempotency_key: str
    requested_by: uuid.UUID | None
    status: RunStatus = RunStatus.QUEUED
    chat_id: uuid.UUID | None = None
    attempt_id: uuid.UUID | None = None
    review_run_id: uuid.UUID | None = None
    client_message_id: uuid.UUID | None = None
    agent_run_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None
