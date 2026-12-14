"""Apply AssignmentAgent ``draft`` events (operations, not a full list) to a draft version."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import structlog

from skillproof.application.assignments.common import next_question_position, renumber_requirements
from skillproof.application.dto.agents import DraftSnapshot
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.domain.assignments import rules
from skillproof.domain.assignments.entities import (
    AssignmentVersion,
    Question,
    QuestionKind,
    Requirement,
    RequirementSourceKind,
    UpdatedBy,
)
from skillproof.domain.common.errors import ValidationError

logger = structlog.get_logger()

SOURCE_KINDS = {kind.value for kind in RequirementSourceKind}


@dataclass(slots=True)
class DraftApplyResult:
    requirement_ids: list[uuid.UUID] = field(default_factory=list)
    question_ids: list[uuid.UUID] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)


async def snapshot(uow: UnitOfWork, version: AssignmentVersion) -> DraftSnapshot:
    requirements = await uow.requirements.list_by_version(version.id)
    questions = await uow.questions.list_by_version(version.id)
    return DraftSnapshot(
        requirements=[
            {
                "id": str(r.id),
                "position": r.position,
                "text": r.text,
                "check_hint": r.check_hint,
                "sources": r.sources,
                "updated_by": r.updated_by.value,
            }
            for r in requirements
        ],
        questions=[
            {
                "id": str(q.id),
                "kind": q.kind.value,
                "position": q.position,
                "text": q.text,
                "options": q.options,
                "correct_option": q.correct_option,
                "reference_answer": q.reference_answer,
            }
            for q in questions
        ],
    )


def _sources(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return [{"kind": RequirementSourceKind.CHAT.value, "label": "Сообщение чата", "ref": None}]
    result = []
    for item in raw:
        if isinstance(item, dict) and item.get("kind") in SOURCE_KINDS:
            result.append({"kind": item["kind"], "label": item.get("label"), "ref": item.get("ref")})
    return result or [{"kind": RequirementSourceKind.CHAT.value, "label": "Сообщение чата", "ref": None}]


def _parse_id(raw: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        return None


async def apply_assignment_draft(
    uow: UnitOfWork, version: AssignmentVersion, data: dict[str, Any], request_started_at: datetime
) -> DraftApplyResult:
    """Manual edits made after the agent run started win over the agent (section 5.3)."""
    result = DraftApplyResult(conflicts=[c for c in data.get("conflicts") or [] if isinstance(c, dict)])
    requirements = {r.id: r for r in await uow.requirements.list_by_version(version.id)}
    next_position = max((r.position for r in requirements.values()), default=0) + 1

    def manual_after_start(req: Requirement) -> bool:
        return (
            req.updated_by is UpdatedBy.TEACHER and req.updated_at is not None and req.updated_at > request_started_at
        )

    for op in data.get("requirement_ops") or []:
        if not isinstance(op, dict):
            continue
        kind = op.get("op")
        nested = op.get("requirement")
        payload: dict[str, Any] = nested if isinstance(nested, dict) else op
        text = str(payload.get("text") or "").strip()
        if kind == "add" and text:
            req = Requirement(
                version_id=version.id,
                position=next_position,
                text=text,
                check_hint=(str(payload.get("check_hint")).strip() or None) if payload.get("check_hint") else None,
                sources=_sources(payload.get("sources")),
                updated_by=UpdatedBy.AGENT,
            )
            next_position += 1
            uow.requirements.add(req)
            requirements[req.id] = req
            result.requirement_ids.append(req.id)
            continue
        rid = _parse_id(op.get("requirement_id") or payload.get("id"))
        target = requirements.get(rid) if rid else None
        if target is None:
            continue
        if manual_after_start(target):
            result.conflicts.append(
                {"requirement_id": str(target.id), "reason": "manual_edit_wins", "message": "Пункт изменён вручную"}
            )
            continue
        if kind == "update" and text:
            target.text = text
            if "check_hint" in payload:
                target.check_hint = str(payload.get("check_hint") or "").strip() or None
            if "sources" in payload:
                target.sources = _sources(payload.get("sources"))
            target.updated_by = UpdatedBy.AGENT
            result.requirement_ids.append(target.id)
        elif kind == "remove":
            await uow.requirements.delete(target)
            del requirements[target.id]
            result.requirement_ids.append(target.id)
    await uow.flush()
    renumber_requirements(list(requirements.values()))

    existing_questions = list(await uow.questions.list_by_version(version.id))
    for raw in data.get("questions") or []:
        if not isinstance(raw, dict):
            continue
        try:
            kind = QuestionKind(str(raw.get("kind")))
            options = raw.get("options") if isinstance(raw.get("options"), list) else None
            correct = raw.get("correct_option")
            correct_index = _correct_index(options, correct)
            text = str(raw.get("text") or "").strip()
            rules.validate_question(kind, text, options, correct_index)
        except (ValueError, ValidationError) as exc:
            logger.warning("agent_question_rejected", error=str(exc))
            continue
        question = Question(
            version_id=version.id,
            kind=kind,
            position=next_question_position(existing_questions, kind),
            text=text,
            options=[str(o) for o in options] if options else None,
            correct_option=correct_index,
            reference_answer=str(raw.get("reference_answer") or "").strip() or None,
        )
        uow.questions.add(question)
        existing_questions.append(question)
        result.question_ids.append(question.id)
    return result


def _correct_index(options: list[Any] | None, correct: Any) -> int | None:
    """The agent names the correct option by its text (``docs/agents/prd.md``); an index is accepted too."""
    if not options or correct is None:
        return None
    texts = [str(o) for o in options]
    if isinstance(correct, str) and correct in texts:
        return texts.index(correct)
    if isinstance(correct, int) and not isinstance(correct, bool) and 0 <= correct < len(texts):
        return correct
    return None
