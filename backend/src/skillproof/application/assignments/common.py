import uuid
from collections.abc import Sequence

from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.domain.assignments.entities import (
    Assignment,
    AssignmentVersion,
    Question,
    QuestionKind,
    Requirement,
    VersionStatus,
)
from skillproof.domain.common.errors import NotFoundError


async def load_assignment(uow: UnitOfWork, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> Assignment:
    assignment = await uow.assignments.get_for_teacher(assignment_id, teacher_id)
    if assignment is None:
        raise NotFoundError("assignment.not_found", "Работа не найдена")
    return assignment


async def load_draft(
    uow: UnitOfWork, teacher_id: uuid.UUID, assignment_id: uuid.UUID
) -> tuple[Assignment, AssignmentVersion]:
    assignment = await load_assignment(uow, teacher_id, assignment_id)
    version = await uow.versions.get(assignment.draft_version_id) if assignment.draft_version_id else None
    if version is None or version.status is not VersionStatus.DRAFT:
        raise NotFoundError("assignment.draft.not_found", "Черновика нет")
    return assignment, version


def renumber_requirements(items: Sequence[Requirement]) -> None:
    for position, item in enumerate(sorted(items, key=lambda r: r.position), start=1):
        item.position = position


def renumber_questions(items: Sequence[Question]) -> None:
    for kind in QuestionKind:
        same = sorted((q for q in items if q.kind is kind), key=lambda q: q.position)
        for position, item in enumerate(same, start=1):
            item.position = position


def next_question_position(items: Sequence[Question], kind: QuestionKind) -> int:
    return max((q.position for q in items if q.kind is kind), default=0) + 1


def has_source(sources: list[dict[str, object]], kind: str) -> bool:
    return any(source.get("kind") == kind for source in sources)
