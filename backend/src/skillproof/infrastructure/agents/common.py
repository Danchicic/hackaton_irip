import dataclasses
import uuid
from datetime import UTC, datetime
from typing import Any

from skillproof.application.dto.agents import (
    AgentChatMessage,
    AgentRunState,
    DraftSnapshot,
    FileLink,
    MemoryRuleData,
    SandboxAccess,
)
from skillproof.domain.reviews.entities import RunStatus


def file_link(link: FileLink | None) -> dict[str, Any] | None:
    return dataclasses.asdict(link) if link else None


def sandbox(access: SandboxAccess | None) -> dict[str, Any] | None:
    return dataclasses.asdict(access) if access else None


def draft(snapshot: DraftSnapshot) -> dict[str, Any]:
    return {
        "requirements": [
            {k: v for k, v in r.items() if k in {"id", "text", "check_hint", "sources", "updated_by"}}
            for r in snapshot.requirements
        ],
        "questions": [
            {
                "id": q.get("id"),
                "kind": q.get("kind"),
                "text": q.get("text"),
                "options": q.get("options") or [],
                "correct_option": _option_text(q.get("options"), q.get("correct_option")),
                "reference_answer": q.get("reference_answer"),
            }
            for q in snapshot.questions
        ],
    }


def parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        return datetime.now(UTC)


def chat_message(raw: dict[str, Any]) -> AgentChatMessage:
    return AgentChatMessage(
        id=str(raw.get("id")),
        role=str(raw.get("role")),
        text=str(raw.get("text") or ""),
        created_at=parse_dt(raw.get("created_at")),
        run_id=str(raw["run_id"]) if raw.get("run_id") else None,
        run_status=raw.get("run_status"),
        steps=list(raw.get("steps") or []),
        evidence=list(raw.get("evidence") or []),
        draft=raw.get("draft"),
    )


def run_state(raw: dict[str, Any]) -> AgentRunState:
    try:
        status = RunStatus(str(raw.get("status")))
    except ValueError:
        status = RunStatus.RUNNING
    return AgentRunState(
        run_id=str(raw.get("run_id")),
        status=status,
        result=raw.get("result"),
        partial_reason=raw.get("partial_reason"),
        error=raw.get("error"),
    )


def memory_rule(raw: dict[str, Any]) -> MemoryRuleData:
    return MemoryRuleData(
        id=str(raw["id"]),
        teacher_id=uuid.UUID(str(raw["teacher_id"])),
        discipline_id=uuid.UUID(str(raw["discipline_id"])),
        text=str(raw.get("text") or ""),
        source_ref=raw.get("source_ref"),
    )


def _option_text(options: Any, correct: Any) -> str | None:
    """Backend stores the index of the correct option, the agent service expects its text."""
    if isinstance(options, list) and isinstance(correct, int) and 0 <= correct < len(options):
        return str(options[correct])
    return None
