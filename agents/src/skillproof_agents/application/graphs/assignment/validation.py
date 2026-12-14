"""Code-level validation of AssignmentAgent proposals."""

import re
from dataclasses import dataclass, field
from typing import Literal

from skillproof_agents.application.dto import AssignmentDraft, DraftRequirement
from skillproof_agents.application.graphs.assignment.schemas import AssignmentProposal

_WORD = re.compile(r"[\wА-Яа-яЁё]+")


@dataclass(slots=True)
class ValidationContext:
    mode: Literal["message", "questions"]
    draft: AssignmentDraft
    teacher_text: str
    message_ref: str
    methodology_enabled: bool
    memory_enabled: bool
    outline_ids: set[str] = field(default_factory=set)
    memory_rule_ids: set[str] = field(default_factory=set)
    question_kind: str | None = None
    question_count: int | None = None


def explicitly_requested(requirement: DraftRequirement, position: int, text: str) -> bool:
    """A manual requirement may change only if the teacher's message points at it."""
    lowered = text.lower()
    if requirement.id.lower() in lowered:
        return True
    if re.search(rf"(требовани\w*|пункт\w*|п\.|№)\s*№?\s*{position}\b", lowered):
        return True
    words = {w for w in _WORD.findall(requirement.text.lower()) if len(w) > 3}
    if not words:
        return False
    mentioned = {w for w in _WORD.findall(lowered) if len(w) > 3}
    return len(words & mentioned) / len(words) >= 0.6


def normalize_proposal(proposal: AssignmentProposal, ctx: ValidationContext) -> AssignmentProposal:
    """Deterministic fixes that do not change meaning: chat sources point to this message."""
    for op in proposal.requirement_ops:
        for source in op.sources:
            if source.kind == "chat" and not source.ref:
                source.ref = ctx.message_ref
    return proposal


def validate_proposal(proposal: AssignmentProposal, ctx: ValidationContext) -> list[str]:
    errors: list[str] = []
    positions = {r.id: (i + 1, r) for i, r in enumerate(ctx.draft.requirements)}
    add_count = sum(1 for op in proposal.requirement_ops if op.op == "add")
    temp_ids = {f"new-{i + 1}" for i in range(add_count)}

    if ctx.mode == "questions":
        if proposal.requirement_ops:
            errors.append("В режиме генерации вопросов requirement_ops должен быть пустым")
        if not proposal.questions:
            errors.append("Не сгенерировано ни одного вопроса")
        if ctx.question_count is not None and len(proposal.questions) > ctx.question_count:
            errors.append(f"Запрошено не больше {ctx.question_count} вопросов")
        wrong = [q.text for q in proposal.questions if q.kind != ctx.question_kind]
        if wrong:
            errors.append(f"Нужны только вопросы типа {ctx.question_kind}")

    for index, op in enumerate(proposal.requirement_ops):
        label = f"requirement_ops[{index}]"
        if op.op in ("update", "remove"):
            if not op.requirement_id or op.requirement_id not in positions:
                errors.append(f"{label}: требование {op.requirement_id!r} отсутствует в черновике")
                continue
            position, requirement = positions[op.requirement_id]
            if requirement.is_manual and not explicitly_requested(requirement, position, ctx.teacher_text):
                errors.append(
                    f"{label}: требование {op.requirement_id} изменено преподавателем вручную; "
                    "менять его можно только по явной просьбе"
                )
            if op.op == "update" and not (op.text or op.check_hint or op.sources):
                errors.append(f"{label}: update без изменений")
        if op.op == "add":
            if not op.text:
                errors.append(f"{label}: у нового требования нет текста")
            if not op.sources:
                errors.append(f"{label}: у нового требования нет источника")
        for source in op.sources:
            if source.kind == "methodology":
                if not ctx.methodology_enabled:
                    errors.append(f"{label}: методичка выключена, ссылаться на неё нельзя")
                elif ctx.outline_ids and source.ref not in ctx.outline_ids:
                    errors.append(f"{label}: раздела методички {source.ref!r} нет в оглавлении")
            elif source.kind == "memory":
                if not ctx.memory_enabled:
                    errors.append(f"{label}: память выключена, ссылаться на правила нельзя")
                elif source.ref not in ctx.memory_rule_ids:
                    errors.append(f"{label}: правило памяти {source.ref!r} не найдено")
            elif source.kind == "chat" and source.ref != ctx.message_ref:
                errors.append(f"{label}: источник chat должен ссылаться на {ctx.message_ref}")
            elif source.kind == "manual":
                # The model may carry over an existing manual marker on update, never invent one.
                current = positions.get(op.requirement_id or "")
                if not (op.op == "update" and current and current[1].is_manual):
                    errors.append(f"{label}: источник manual ставит только преподаватель")

    for index, question in enumerate(proposal.questions):
        label = f"questions[{index}]"
        if not question.reference_answer.strip():
            errors.append(f"{label}: нет эталонного ответа")
        if question.kind == "closed":
            if len(question.options) < 2:
                errors.append(f"{label}: у закрытого вопроса меньше двух вариантов")
            if question.correct_option not in question.options:
                errors.append(f"{label}: верный вариант не входит в варианты ответа")

    known = set(positions) | temp_ids
    for index, conflict in enumerate(proposal.conflicts):
        missing = [rid for rid in conflict.requirement_ids if rid not in known]
        if missing:
            errors.append(f"conflicts[{index}]: неизвестные требования {missing}")
    return errors
