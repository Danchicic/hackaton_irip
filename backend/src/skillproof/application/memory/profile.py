"""Teacher preference profile (docs/specs/skillproof-long-term-memory.md).

On publication the backend sends the agents the publication context: owner, discipline, assignment, version,
the chat session and the approved requirements with sources. The agents read the chat themselves, infer
preferences and count independent assignments. The teacher views, corrects and deletes them here.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

import structlog

from skillproof.application.dto.agents import PreferenceData, ProfileRequirement, ProfileUpdateInput
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.domain.assignments.entities import VersionStatus
from skillproof.domain.common.errors import NotFoundError

logger = structlog.get_logger()


@dataclass(frozen=True, slots=True)
class PreferenceBasis:
    assignment_id: uuid.UUID | None
    assignment_title: str | None
    discipline_name: str | None
    version_number: int


@dataclass(frozen=True, slots=True)
class PreferenceView:
    id: str
    scope: str
    discipline_id: uuid.UUID | None
    discipline_name: str | None
    kind: str
    statement: str
    applies_when: str
    action: str
    state: str
    state_reason: str | None
    version: int
    edited_by_teacher: bool
    updated_at: datetime
    basis: list[PreferenceBasis] = field(default_factory=list)


def _uuid(value: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


class ProfileService:
    def __init__(self, uow: UnitOfWork, agents: AgentClient) -> None:
        self._uow = uow
        self._agents = agents

    async def publish(self, version_id: uuid.UUID) -> str | None:
        """Background task after publication; the same version always gives the same agents run."""
        version = await self._uow.versions.get(version_id)
        if version is None or version.status is not VersionStatus.PUBLISHED:
            logger.info("profile_update_skipped", version_id=str(version_id), reason="not_published")
            return None
        assignment = await self._uow.assignments.get(version.assignment_id)
        if assignment is None:
            return None
        chat = await self._uow.agent_chats.get_for_version(version.id)
        requirements = await self._uow.requirements.list_by_version(version.id)
        payload = ProfileUpdateInput(
            teacher_id=assignment.teacher_id,
            discipline_id=assignment.discipline_id,
            assignment_id=assignment.id,
            version_id=version.id,
            version_number=version.number,
            session_id=chat.agent_session_id if chat is not None else None,
            requirements=[
                ProfileRequirement(id=str(r.id), text=r.text, check_hint=r.check_hint, sources=list(r.sources))
                for r in sorted(requirements, key=lambda r: r.position)
            ],
        )
        run_id = await self._agents.start_profile_update(payload, f"profile:{version.id}")
        logger.info("profile_update_requested", version_id=str(version.id), run_id=run_id)
        return run_id

    async def list(self, teacher_id: uuid.UUID) -> list[PreferenceView]:
        discipline_ids = await self._uow.teaching_loads.discipline_ids(teacher_id)
        items = await self._agents.list_preferences(teacher_id, discipline_ids)
        names: dict[uuid.UUID, str] = {}
        titles: dict[uuid.UUID, str] = {}

        async def discipline_name(discipline_id: uuid.UUID | None) -> str | None:
            if discipline_id is None:
                return None
            if discipline_id not in names:
                discipline = await self._uow.disciplines.get(discipline_id)
                names[discipline_id] = discipline.name if discipline is not None else ""
            return names[discipline_id] or None

        async def assignment_title(assignment_id: uuid.UUID | None, version_id: uuid.UUID | None) -> str | None:
            if assignment_id is None:
                return None
            if assignment_id not in titles:
                assignment = await self._uow.assignments.get(assignment_id)
                title = ""
                if assignment is not None and assignment.teacher_id == teacher_id:
                    version = await self._uow.versions.get(version_id) if version_id else None
                    if version is None and assignment.published_version_id:
                        version = await self._uow.versions.get(assignment.published_version_id)
                    title = version.title if version is not None else ""
                titles[assignment_id] = title
            return titles[assignment_id] or None

        views: list[PreferenceView] = []
        for item in items:
            discipline_id = _uuid(item.discipline_id)
            basis = [
                PreferenceBasis(
                    assignment_id=_uuid(c.assignment_id),
                    assignment_title=await assignment_title(_uuid(c.assignment_id), _uuid(c.version_id)),
                    discipline_name=await discipline_name(_uuid(c.discipline_id)),
                    version_number=c.version_number,
                )
                for c in item.confirmations
            ]
            views.append(_view(item, discipline_id, await discipline_name(discipline_id), basis))
        order = {"active": 0, "observed": 1, "suspended": 2}
        return sorted(views, key=lambda v: (order.get(v.state, 3), v.statement))

    async def update(self, teacher_id: uuid.UUID, preference_id: str, changes: dict[str, str]) -> PreferenceView:
        try:
            item = await self._agents.update_preference(teacher_id, preference_id, changes)
        except NotFoundError as exc:
            raise NotFoundError("preference.not_found", "Предпочтение не найдено") from exc
        return next(v for v in await self.list(teacher_id) if v.id == item.id)

    async def delete(self, teacher_id: uuid.UUID, preference_id: str) -> None:
        try:
            await self._agents.delete_preference(teacher_id, preference_id)
        except NotFoundError as exc:
            raise NotFoundError("preference.not_found", "Предпочтение не найдено") from exc
        logger.info("preference_deleted", preference_id=preference_id)


def _view(
    item: PreferenceData, discipline_id: uuid.UUID | None, discipline_name: str | None, basis: list[PreferenceBasis]
) -> PreferenceView:
    return PreferenceView(
        id=item.id,
        scope=item.scope,
        discipline_id=discipline_id,
        discipline_name=discipline_name,
        kind=item.kind,
        statement=item.statement,
        applies_when=item.applies_when,
        action=item.action,
        state=item.state,
        state_reason=item.state_reason,
        version=item.version,
        edited_by_teacher=item.edited_by_teacher,
        updated_at=item.updated_at,
        basis=basis,
    )
