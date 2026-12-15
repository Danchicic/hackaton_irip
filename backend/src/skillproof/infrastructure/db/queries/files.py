import uuid

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from skillproof.application.interfaces.queries import FileAccessQueries
from skillproof.domain.assignments.entities import VersionStatus
from skillproof.infrastructure.db import tables as t


class SqlFileAccessQueries(FileAccessQueries):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def can_download(self, file_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        f, v, a, s, at, st, pr, u = (
            t.files.c,
            t.assignment_versions.c,
            t.assignments.c,
            t.submissions.c,
            t.submission_attempts.c,
            t.pipeline_stages.c,
            t.pipeline_runs.c,
            t.users.c,
        )
        user_group = select(u.group_id).where(u.id == user_id).scalar_subquery()
        methodology = exists(
            select(v.id)
            .join(t.assignments, a.id == v.assignment_id)
            .where(
                or_(v.methodology_file_id == file_id, v.template_file_id == file_id),
                or_(
                    a.teacher_id == user_id,
                    (a.group_id == user_group)
                    & a.deleted_at.is_(None)
                    & v.status.in_([VersionStatus.PUBLISHED, VersionStatus.SUPERSEDED]),
                ),
            )
        )
        owner_or_teacher = or_(s.student_id == user_id, a.teacher_id == user_id)
        attempt_file = exists(
            select(at.id)
            .join(t.submissions, s.id == at.submission_id)
            .join(t.assignments, a.id == s.assignment_id)
            .where(or_(at.file_id == file_id, at.archive_file_id == file_id), owner_or_teacher)
        )
        stage_log = exists(
            select(st.id)
            .join(t.pipeline_runs, pr.id == st.run_id)
            .join(t.submission_attempts, at.id == pr.attempt_id)
            .join(t.submissions, s.id == at.submission_id)
            .join(t.assignments, a.id == s.assignment_id)
            .where(st.log_file_id == file_id, owner_or_teacher)
        )
        stmt = select(
            exists().where(f.id == file_id, or_(f.uploaded_by == user_id, methodology, attempt_file, stage_log))
        )
        return bool(await self._session.scalar(stmt))
