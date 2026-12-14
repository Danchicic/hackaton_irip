"""Teacher long-term memory: proxy to the agent service and sync on publication (section 8)."""

import uuid

import structlog

from skillproof.application.dto.agents import MemoryRuleData
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.domain.assignments.entities import RequirementSourceKind, VersionStatus
from skillproof.domain.common.errors import AccessDeniedError

logger = structlog.get_logger()

MEMORY_SOURCES = {RequirementSourceKind.CHAT.value, RequirementSourceKind.MANUAL.value}


class MemoryService:
    def __init__(self, uow: UnitOfWork, agents: AgentClient) -> None:
        self._uow = uow
        self._agents = agents

    async def list_rules(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> list[MemoryRuleData]:
        await self._ensure_discipline(teacher_id, discipline_id)
        return await self._agents.list_memory_rules(teacher_id, discipline_id)

    async def create_rule(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, text: str) -> MemoryRuleData:
        await self._ensure_discipline(teacher_id, discipline_id)
        return await self._agents.create_memory_rule(teacher_id, discipline_id, text.strip(), None)

    async def update_rule(
        self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, rule_id: str, text: str
    ) -> MemoryRuleData:
        await self._ensure_discipline(teacher_id, discipline_id)
        return await self._agents.update_memory_rule(rule_id, teacher_id, discipline_id, text.strip())

    async def delete_rule(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, rule_id: str) -> None:
        await self._ensure_discipline(teacher_id, discipline_id)
        await self._agents.delete_memory_rule(rule_id, teacher_id, discipline_id)

    async def sync_published_version(self, version_id: uuid.UUID) -> int:
        """Publication = confirmation: requirements from chat or manual edits go to memory."""
        version = await self._uow.versions.get(version_id)
        assignment = await self._uow.assignments.get(version.assignment_id) if version else None
        if version is None or assignment is None or version.status is not VersionStatus.PUBLISHED:
            return 0
        synced = 0
        for requirement in await self._uow.requirements.list_by_version(version.id):
            kinds = {str(s.get("kind")) for s in requirement.sources}
            if not kinds & MEMORY_SOURCES:
                continue
            await self._agents.create_memory_rule(
                assignment.teacher_id,
                assignment.discipline_id,
                requirement.text,
                f"requirement:{version.id}:{requirement.id}",
            )
            synced += 1
        logger.info("memory_rules_synced", version_id=str(version_id), count=synced)
        return synced

    async def _ensure_discipline(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> None:
        if not await self._uow.teaching_loads.teaches_discipline(teacher_id, discipline_id):
            raise AccessDeniedError("memory.discipline.forbidden", "Нет доступа к дисциплине")
