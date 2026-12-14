"""Chat sessions and messages."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID


class ChatKind(StrEnum):
    ASSIGNMENT = "assignment"
    SUBMISSION = "submission"


class ChatRole(StrEnum):
    TEACHER = "teacher"
    ASSISTANT = "assistant"


@dataclass(slots=True)
class ChatSession:
    id: UUID
    kind: ChatKind
    created_at: datetime
    teacher_id: str | None = None
    discipline_id: str | None = None
    assignment_version_ref: str | None = None
    attempt_id: str | None = None
    review_run_id: UUID | None = None


@dataclass(slots=True)
class ChatMessage:
    id: UUID
    session_id: UUID
    role: ChatRole
    text: str
    created_at: datetime
    run_id: UUID | None = None
    run_status: str | None = None
    steps: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    draft: dict[str, Any] | None = None

    def to_public(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "role": self.role.value,
            "text": self.text,
            "created_at": self.created_at.isoformat(),
            "run_id": str(self.run_id) if self.run_id else None,
            "run_status": self.run_status,
            "steps": self.steps,
            "evidence": self.evidence,
            "draft": self.draft,
        }
