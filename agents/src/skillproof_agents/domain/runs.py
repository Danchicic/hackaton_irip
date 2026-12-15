"""Agent run lifecycle."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID


class AgentName(StrEnum):
    ASSIGNMENT = "assignment"
    REVIEW = "review"
    ASSISTANT = "assistant"


class RunOperation(StrEnum):
    ASSIGNMENT_MESSAGE = "assignment_message"
    ASSIGNMENT_QUESTIONS = "assignment_questions"
    REVIEW = "review"
    INDIVIDUAL_QUESTIONS = "individual_questions"
    SUBMISSION_MESSAGE = "submission_message"
    PROFILE_UPDATE = "profile_update"


QUEUED_OPERATIONS: frozenset[RunOperation] = frozenset(
    {RunOperation.REVIEW, RunOperation.INDIVIDUAL_QUESTIONS, RunOperation.PROFILE_UPDATE}
)
CHAT_OPERATIONS: frozenset[RunOperation] = frozenset(
    {
        RunOperation.ASSIGNMENT_MESSAGE,
        RunOperation.ASSIGNMENT_QUESTIONS,
        RunOperation.SUBMISSION_MESSAGE,
    }
)


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"

    @property
    def is_terminal(self) -> bool:
        return self in TERMINAL_STATUSES


TERMINAL_STATUSES: frozenset[RunStatus] = frozenset({RunStatus.COMPLETED, RunStatus.PARTIAL, RunStatus.FAILED})

_ALLOWED_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.QUEUED: frozenset({RunStatus.RUNNING, RunStatus.FAILED}),
    # running -> running happens when an expired lease is re-claimed.
    RunStatus.RUNNING: frozenset({RunStatus.RUNNING, RunStatus.COMPLETED, RunStatus.PARTIAL, RunStatus.FAILED}),
}


def can_transition(current: RunStatus, target: RunStatus) -> bool:
    return target in _ALLOWED_TRANSITIONS.get(current, frozenset())


@dataclass(slots=True)
class RunError:
    code: str
    message: str


@dataclass(slots=True)
class AgentRun:
    id: UUID
    agent: AgentName
    operation: RunOperation
    idempotency_key: str
    status: RunStatus
    input: dict[str, Any]
    created_at: datetime
    session_id: UUID | None = None
    result: dict[str, Any] | None = None
    events: list[dict[str, Any]] | None = None
    error: RunError | None = None
    partial_reason: str | None = None
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    recovery_count: int = 0
    prompt_version: str | None = None
    model: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    context: dict[str, Any] = field(default_factory=dict)
