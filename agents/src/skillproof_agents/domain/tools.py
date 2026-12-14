"""Tool calls and evidence produced by them."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID


class ToolEffect(StrEnum):
    READ = "read"
    WRITE = "write"


class ToolCallStatus(StrEnum):
    STARTED = "started"
    FINISHED = "finished"
    FAILED = "failed"
    # The process died while a state-changing call was in flight: outcome unknown.
    UNKNOWN = "unknown"


class EvidenceKind(StrEnum):
    FILE = "file"
    PAGE = "page"
    LOG = "log"
    TEST = "test"
    HTTP = "http"


@dataclass(slots=True)
class ToolCall:
    id: UUID
    run_id: UUID
    scope: str
    tool: str
    effect: ToolEffect
    args: dict[str, Any]
    status: ToolCallStatus
    started_at: datetime
    finished_at: datetime | None = None
    duration_ms: int | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


@dataclass(slots=True)
class Evidence:
    id: UUID
    run_id: UUID
    kind: EvidenceKind
    ref: str
    excerpt: str
    scope: str
    tool_call_id: UUID | None = None

    def to_public(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "kind": self.kind.value,
            "ref": self.ref,
            "excerpt": self.excerpt,
            "run_id": str(self.run_id),
        }
