import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from skillproof.application.dto.identity import MeDTO
from skillproof.application.interfaces.queries import IdentityQueries
from skillproof.config import Settings
from skillproof.domain.common.errors import AuthenticationError
from skillproof.infrastructure.db import tables as t
from skillproof.infrastructure.db.queries.common import current_semester, named


class SqlIdentityQueries(IdentityQueries):
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    async def me(self, user_id: uuid.UUID) -> MeDTO:
        u, g = t.users.c, t.groups.c
        row = (
            await self._session.execute(
                select(
                    u.id,
                    u.login,
                    u.full_name,
                    u.short_name,
                    u.role,
                    u.is_active,
                    g.id.label("gid"),
                    g.name.label("gname"),
                )
                .select_from(t.users.outerjoin(t.groups, g.id == u.group_id))
                .where(u.id == user_id)
            )
        ).first()
        if row is None or not row.is_active:
            raise AuthenticationError("auth.user.inactive", "Пользователь не найден")
        return MeDTO(
            id=row.id,
            login=row.login,
            full_name=row.full_name,
            short_name=row.short_name,
            role=row.role,
            group=named(row.gid, row.gname) if row.gid else None,
            semester=await current_semester(self._session),
            timezone=self._settings.app_timezone,
        )
