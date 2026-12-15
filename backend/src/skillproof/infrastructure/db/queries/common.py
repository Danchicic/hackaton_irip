import uuid
from collections.abc import Iterable, Sequence
from typing import Any

from sqlalchemy import ColumnElement, Select, and_, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from skillproof.application.dto.common import FileInfo, NamedRef, SemesterInfo
from skillproof.domain.identity.entities import Role
from skillproof.domain.reviews.entities import RunStatus
from skillproof.infrastructure.db import tables as t

TERMINAL_WITH_RESULT = [RunStatus.COMPLETED, RunStatus.PARTIAL]


async def file_infos(session: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, FileInfo]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    f = t.files.c
    rows = await session.execute(
        select(f.id, f.original_name, f.content_type, f.size_bytes, f.page_count, f.sha256).where(f.id.in_(wanted))
    )
    return {
        row.id: FileInfo(
            id=row.id,
            original_name=row.original_name,
            content_type=row.content_type,
            size_bytes=row.size_bytes,
            page_count=row.page_count,
            sha256=row.sha256,
        )
        for row in rows
    }


async def current_semester(session: AsyncSession) -> SemesterInfo | None:
    s = t.semesters.c
    row = (
        await session.execute(select(s.id, s.name, s.starts_on, s.ends_on).where(s.is_current.is_(True)).limit(1))
    ).first()
    if row is None:
        return None
    return SemesterInfo(id=row.id, name=row.name, starts_on=row.starts_on, ends_on=row.ends_on)


def students_count_subquery() -> Any:
    u = t.users.c
    return (
        select(u.group_id.label("group_id"), func.count(u.id).label("students_count"))
        .where(u.role == Role.STUDENT, u.is_active.is_(True))
        .group_by(u.group_id)
        .subquery("students_count")
    )


def latest_review_subquery() -> Any:
    """Latest review run per attempt (any status)."""
    r = t.review_runs.c
    return (
        select(r.attempt_id, r.id, r.status, r.requirements_passed, r.requirements_total)
        .ext(distinct_on(r.attempt_id))
        .order_by(r.attempt_id, r.number.desc())
        .subquery("latest_review")
    )


def latest_result_subquery() -> Any:
    """Latest review run with results (completed/partial) per attempt — source of «N из M»."""
    r = t.review_runs.c
    return (
        select(r.attempt_id, r.id, r.requirements_passed, r.requirements_total)
        .where(r.status.in_(TERMINAL_WITH_RESULT))
        .ext(distinct_on(r.attempt_id))
        .order_by(r.attempt_id, r.number.desc())
        .subquery("latest_result")
    )


def named(row_id: uuid.UUID, name: str) -> NamedRef:
    return NamedRef(id=row_id, name=name)


def ordered[T](
    stmt: Select[Any], column: ColumnElement[Any], order: str, *tiebreakers: ColumnElement[Any]
) -> Select[Any]:
    primary = column.desc().nulls_last() if order == "desc" else column.asc().nulls_last()
    return stmt.order_by(primary, *tiebreakers)


def all_true(conditions: Sequence[ColumnElement[bool]]) -> ColumnElement[bool]:
    return and_(*conditions)
