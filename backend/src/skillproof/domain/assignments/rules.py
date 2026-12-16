"""Business rules for assignments and versions (sections 3.4, 4.2, 4.6, 5.3, 5.4)."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from skillproof.domain.assignments.entities import (
    AssignmentStatus,
    AssignmentVersion,
    LockableField,
    Question,
    QuestionKind,
    Requirement,
    VersionStatus,
)
from skillproof.domain.common.errors import ConflictError, ValidationError

DEADLINE_TIME = time(23, 59, 59)
MAX_TITLE_LENGTH = 300


def deadline_from_date(deadline_date: date, timezone: str) -> datetime:
    """A deadline entered as a date means 23:59:59 of that date in ``APP_TIMEZONE``."""
    local = datetime.combine(deadline_date, DEADLINE_TIME, tzinfo=ZoneInfo(timezone))
    return local.astimezone(UTC)


def deadline_date_of(deadline_at: datetime, timezone: str) -> date:
    return deadline_at.astimezone(ZoneInfo(timezone)).date()


def validate_title(title: str) -> str:
    cleaned = title.strip()
    if not cleaned:
        raise ValidationError("assignment.title.empty", "Укажите название", {"title": "required"})
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise ValidationError("assignment.title.too_long", "Слишком длинное название", {"title": "too_long"})
    return cleaned


def validate_question(kind: QuestionKind, text: str, options: Sequence[str] | None, correct_option: int | None) -> None:
    if not text.strip():
        raise ValidationError("question.text.empty", "Текст вопроса пуст", {"text": "required"})
    if kind is QuestionKind.CLOSED:
        if not options or len(options) < 2:
            raise ValidationError(
                "question.options.too_few", "У закрытого вопроса нужно минимум два варианта", {"options": "too_few"}
            )
        if correct_option is None or not 0 <= correct_option < len(options):
            raise ValidationError(
                "question.correct_option.invalid",
                "Верный вариант должен входить в варианты",
                {"correct_option": "invalid"},
            )
    elif options:
        raise ValidationError(
            "question.options.not_allowed", "У открытого вопроса нет вариантов", {"options": "not_allowed"}
        )


def ensure_publishable(
    version: AssignmentVersion, requirements: Sequence[Requirement], questions: Sequence[Question], now: datetime
) -> None:
    if version.status is not VersionStatus.DRAFT:
        raise ConflictError("assignment.publish.not_draft", "Опубликовать можно только черновик")
    if not version.title.strip():
        raise ValidationError("assignment.publish.no_title", "Укажите название", {"title": "required"})
    if version.deadline_at <= now:
        raise ValidationError(
            "assignment.publish.deadline_passed", "Дедлайн должен быть в будущем", {"deadline_date": "past"}
        )
    if not requirements:
        raise ValidationError("assignment.publish.no_requirements", "Добавьте хотя бы одно требование")
    for question in questions:
        validate_question(question.kind, question.text, question.options, question.correct_option)


def locked_fields(has_submissions: bool) -> list[LockableField]:
    if not has_submissions:
        return []
    return [LockableField.DISCIPLINE, LockableField.GROUP, LockableField.SUBMISSION_FORMAT]


def ensure_not_locked(changed: set[LockableField], has_submissions: bool) -> None:
    blocked = changed & set(locked_fields(has_submissions))
    if blocked:
        names = ", ".join(sorted(f.value for f in blocked))
        raise ConflictError("assignment.edit.locked_field", f"Нельзя менять {names}: по заданию уже есть сдачи")


def compute_status(deadline_at: datetime, now: datetime, submitted: int, graded: int) -> AssignmentStatus:
    """Section 4.6: open before the deadline, then reviewing until every submission is graded."""
    if deadline_at > now:
        return AssignmentStatus.OPEN
    if submitted > graded:
        return AssignmentStatus.REVIEWING
    return AssignmentStatus.DONE


PROFILE_CAPTION_SEPARATOR = " Здесь: "


def without_stale_profile_note(sources: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """After a manual edit the agent's «Здесь: …» note describes the old wording: keep only the general caption.

    The profile source itself (kind, ref to the preference version) stays, so the contribution remains traceable.
    """
    result: list[dict[str, Any]] = []
    for source in sources:
        label = source.get("label")
        if source.get("kind") == "profile" and isinstance(label, str) and PROFILE_CAPTION_SEPARATOR in label:
            source = {**source, "label": label.split(PROFILE_CAPTION_SEPARATOR, 1)[0].rstrip()}
        result.append(source)
    return result
