"""Code-level validation of AssignmentAgent proposals."""

import re
from dataclasses import dataclass, field
from typing import Literal

from skillproof_agents.application.dto import AssignmentDraft, DraftRequirement
from skillproof_agents.application.graphs.assignment.schemas import AssignmentProposal, SourceOut
from skillproof_agents.domain.profile import parse_preference_ref

_WORD = re.compile(r"[\wА-Яа-яЁё]+")
# The teacher's refusal that removes the suggestion from the current draft.
DECLINED_HERE = frozenset({"only_here", "unclear"})


@dataclass(slots=True)
class ValidationContext:
    mode: Literal["message", "questions"]
    draft: AssignmentDraft
    teacher_text: str
    message_ref: str
    methodology_enabled: bool
    memory_enabled: bool
    outline_ids: set[str] = field(default_factory=set)
    # section id -> "Методичка: 3. Требования, стр. 1": the label shown to the teacher comes from the outline
    outline_labels: dict[str, str] = field(default_factory=dict)
    memory_rule_ids: set[str] = field(default_factory=set)
    # rule_id -> text of explicit discipline rules loaded for this turn
    memory_rule_texts: dict[str, str] = field(default_factory=dict)
    # Explicit rules that this turn must either cite in a requirement or skip with a reason.
    rules_to_cover: set[str] = field(default_factory=set)
    # preference ref ("preference:<id>@<version>") -> (statement, independent assignments) loaded for this turn
    preferences: dict[str, tuple[str, int]] = field(default_factory=dict)
    # Offered preferences the selection matched to an operation and a means of checking: they cannot be skipped.
    applicable_preferences: set[str] = field(default_factory=set)
    # ref -> preference id the teacher may talk about in this turn: loaded, applied in this chat or disputed
    feedback_refs: dict[str, str] = field(default_factory=dict)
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


def chat_label(text: str, limit: int = 120) -> str:
    excerpt = " ".join(text.split())
    if len(excerpt) > limit:
        excerpt = excerpt[: limit - 1].rstrip() + "…"
    return f"Чат: «{excerpt}»"


def preference_id_of(source_kind: str, ref: str | None) -> str | None:
    parsed = parse_preference_ref(ref) if source_kind == "profile" else None
    return parsed[0] if parsed else None


def declined_here(proposal: AssignmentProposal) -> set[str]:
    """Preference ids the teacher asked not to apply in this draft."""
    return {
        parsed[0]
        for f in proposal.preference_feedback
        if f.decision in DECLINED_HERE and (parsed := parse_preference_ref(f.ref)) is not None
    }


def carries_preference(requirement: DraftRequirement, preference_ids: set[str]) -> bool:
    return any(preference_id_of(s.kind, s.ref) in preference_ids for s in requirement.sources)


def normalize_proposal(proposal: AssignmentProposal, ctx: ValidationContext) -> AssignmentProposal:
    """Deterministic fixes that do not change meaning: chat sources point to this message."""
    current = {r.id: r for r in ctx.draft.requirements}
    declined = declined_here(proposal)
    for op in proposal.requirement_ops:
        for source in op.sources:
            if source.kind == "chat" and not source.ref:
                source.ref = ctx.message_ref
        existing = current.get(op.requirement_id or "")
        if op.op == "update" and existing is not None and ctx.mode == "message":
            # An update replaces the stored point: keep its sources and text unless the model gives new ones,
            # and record that the change was made at the teacher's request in this message.
            # Sources only accumulate: the model names what it added, it does not drop the point's origin.
            given = {(src.kind, src.ref) for src in op.sources}
            kept = [
                SourceOut.model_validate(src.model_dump())
                for src in existing.sources
                if (src.kind, src.ref) not in given
            ]
            op.sources = [*kept, *op.sources]
            if declined:
                # The teacher refused the suggestion in this draft: the point loses the profile as its source.
                op.sources = [src for src in op.sources if preference_id_of(src.kind, src.ref) not in declined]
            if op.text is None and op.check_hint is not None:
                op.text = existing.text
            changed = (op.text is not None and op.text != existing.text) or (
                op.check_hint is not None and op.check_hint != existing.check_hint
            )
            if changed and not any(src.kind == "chat" and src.ref == ctx.message_ref for src in op.sources):
                op.sources.append(SourceOut(kind="chat", ref=ctx.message_ref))
        for source in op.sources:
            if source.kind == "chat" and source.ref == ctx.message_ref:
                # The teacher sees which reply it was; the label comes from the message, not from the model.
                source.label = chat_label(ctx.teacher_text)
            if source.kind == "methodology" and source.ref in ctx.outline_labels:
                source.label = ctx.outline_labels[source.ref]
            if source.kind == "memory" and source.ref in ctx.memory_rule_texts:
                # The label shows the teacher which saved rule it is; it is taken from the rule, not the model.
                source.label = f"Правило дисциплины: «{ctx.memory_rule_texts[source.ref]}»"
            if source.kind == "profile" and source.ref in ctx.preferences:
                # Which preference and why comes from the profile record; the model only says how it applied it.
                statement, count = ctx.preferences[source.ref]
                applied = (source.label or "").strip()
                if applied.startswith("Ваш подход"):
                    applied = ""
                if not applied:
                    # The model did not say how it applied the preference: the point's own check (or text) in
                    # this draft is that application, so the teacher still sees "why here" next to the source.
                    applied = op.check_hint or op.text or (existing.check_hint or existing.text if existing else "")
                    applied = (applied or "").strip().rstrip(".")
                source.label = f"Ваш подход, подтверждённый в {count} заданиях: {statement.rstrip('.')}." + (
                    f" Здесь: {applied[:200]}" if applied else ""
                )
    return proposal


def cited_rule_ids(proposal: AssignmentProposal) -> set[str]:
    return {
        s.ref
        for op in proposal.requirement_ops
        if op.op != "remove"
        for s in op.sources
        if s.kind == "memory" and s.ref
    }


def cited_preference_refs(proposal: AssignmentProposal) -> set[str]:
    return {
        s.ref
        for op in proposal.requirement_ops
        if op.op != "remove"
        for s in op.sources
        if s.kind == "profile" and s.ref
    }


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
            if (
                requirement.is_manual
                and not explicitly_requested(requirement, position, ctx.teacher_text)
                and not carries_preference(requirement, declined_here(proposal))
            ):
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
        # Sources the point already has were checked when they were added; only new ones are validated here.
        stored = (
            {(src.kind, src.ref) for src in positions[op.requirement_id][1].sources}
            if op.op == "update" and op.requirement_id in positions
            else set()
        )
        for source in op.sources:
            if (source.kind, source.ref) in stored:
                continue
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
            elif source.kind == "profile":
                if not ctx.memory_enabled:
                    errors.append(f"{label}: личностный профиль выключен, ссылаться на предпочтения нельзя")
                elif source.ref not in ctx.preferences:
                    errors.append(f"{label}: предпочтения {source.ref!r} нет в teacher_preferences этого хода")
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

    if ctx.mode == "message" and ctx.memory_enabled and ctx.rules_to_cover:
        skipped = {s.rule_id for s in proposal.skipped_rules if s.reason.strip()}
        for rule_id in sorted(ctx.rules_to_cover - cited_rule_ids(proposal) - skipped):
            errors.append(
                f"Правило дисциплины {rule_id} («{ctx.memory_rule_texts.get(rule_id, '')}») не учтено: добавь "
                "требование с источником memory (или добавь этот источник подходящему пункту через update), "
                "либо укажи правило в skipped_rules с причиной, если к заданию оно не относится"
            )

    builds_requirements = any(op.op in ("add", "update") for op in proposal.requirement_ops)
    if ctx.mode == "message" and ctx.memory_enabled and ctx.preferences and builds_requirements:
        # A preference selected for this assignment is either applied (a point cites it) or skipped with a
        # reason: the teacher should not lose it silently because the model forgot it.
        removed = {op.requirement_id for op in proposal.requirement_ops if op.op == "remove"}
        ops = [op for op in proposal.requirement_ops if op.op != "remove"]
        cited = {s.ref for op in ops for s in op.sources if s.kind == "profile"}
        cited |= {
            s.ref for r in ctx.draft.requirements if r.id not in removed for s in r.sources if s.kind == "profile"
        }
        skipped_prefs = {s.ref for s in proposal.skipped_preferences if s.reason.strip()}
        refused = declined_here(proposal)
        for ref in sorted((set(ctx.preferences) & ctx.applicable_preferences) - cited):
            if preference_id_of("profile", ref) in refused:
                continue
            if ref in skipped_prefs:
                statement = ctx.preferences[ref][0]
                errors.append(
                    f"Предпочтение {ref} («{statement}») подходит к этому заданию: для него уже найдены операция и "
                    "способ проверки (operation, check_means в teacher_preferences). Не пропускай его, а примени к "
                    "пункту об этой операции (источник profile с этим ref)"
                )
        for ref in sorted(set(ctx.preferences) - cited - skipped_prefs):
            if preference_id_of("profile", ref) in refused:
                continue
            errors.append(
                f"Предпочтение {ref} («{ctx.preferences[ref][0]}») не учтено: примени его к подходящему пункту "
                "(источник profile с этим ref) или укажи в skipped_preferences с причиной"
            )

    touched = {op.requirement_id for op in proposal.requirement_ops if op.op in ("update", "remove")}
    for index, feedback in enumerate(proposal.preference_feedback):
        if feedback.ref not in ctx.feedback_refs:
            errors.append(f"preference_feedback[{index}]: предпочтения {feedback.ref!r} нет в контексте этого хода")
    declined = declined_here(proposal) & set(ctx.feedback_refs.values())
    for requirement in ctx.draft.requirements:
        if carries_preference(requirement, declined) and requirement.id not in touched:
            position = positions[requirement.id][0]
            errors.append(
                f"Требование {position} ({requirement.id}) предложено по предпочтению, от которого преподаватель "
                "отказался в этой работе: удали его (remove) или убери из него применение предпочтения (update)"
            )
    if any(f.decision == "unclear" for f in proposal.preference_feedback) and "?" not in proposal.message:
        errors.append(
            "Отказ от предпочтения неоднозначен: в message спроси, не применять его только в этой работе "
            "или больше не предлагать"
        )

    known = set(positions) | temp_ids
    for index, conflict in enumerate(proposal.conflicts):
        missing = [rid for rid in conflict.requirement_ids if rid not in known]
        if missing:
            errors.append(f"conflicts[{index}]: неизвестные требования {missing}")
    return errors
