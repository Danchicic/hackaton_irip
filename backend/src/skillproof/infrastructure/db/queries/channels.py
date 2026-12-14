import uuid

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from skillproof.application.interfaces.queries import ChannelAccessQueries
from skillproof.domain.identity.entities import Role
from skillproof.infrastructure.db import tables as t


class SqlChannelAccessQueries(ChannelAccessQueries):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def can_subscribe(self, user_id: uuid.UUID, role: Role, kind: str, object_id: uuid.UUID) -> bool:
        a, s, at, v, c = (
            t.assignments.c,
            t.submissions.c,
            t.submission_attempts.c,
            t.assignment_versions.c,
            t.agent_chats.c,
        )
        if kind == "submission":
            owner = s.student_id == user_id if role is Role.STUDENT else a.teacher_id == user_id
            stmt = select(
                exists(select(s.id).join(t.assignments, a.id == s.assignment_id).where(s.id == object_id, owner))
            )
        elif kind == "assignment" and role is Role.TEACHER:
            stmt = select(exists().where(a.id == object_id, a.teacher_id == user_id, a.deleted_at.is_(None)))
        elif kind == "chat" and role is Role.TEACHER:
            by_version = exists(
                select(v.id)
                .join(t.assignments, a.id == v.assignment_id)
                .where(v.id == c.assignment_version_id, a.teacher_id == user_id)
            )
            by_attempt = exists(
                select(at.id)
                .join(t.submissions, s.id == at.submission_id)
                .join(t.assignments, a.id == s.assignment_id)
                .where(at.id == c.attempt_id, a.teacher_id == user_id)
            )
            stmt = select(exists().where(c.id == object_id, or_(by_version, by_attempt)))
        else:
            return False
        return bool(await self._session.scalar(stmt))
