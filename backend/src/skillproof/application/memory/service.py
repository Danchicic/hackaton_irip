"""Explicit discipline rules of the teacher: proxy to the agent service (section 8).

Inferred preferences live in the teacher profile (``application/memory/profile.py``).
"""

import uuid

import structlog

from skillproof.application.dto.agents import MemoryRuleData
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.domain.assignments.entities import RequirementSourceKind
from skillproof.domain.common.errors import AccessDeniedError

logger = structlog.get_logger()

MEMORY_SOURCES = {RequirementSourceKind.CHAT.value, RequirementSourceKind.MANUAL.value}
LEGACY_REQUIREMENT_PREFIX = "requirement:"


class MemoryService:
    def __init__(self, uow: UnitOfWork, agents: AgentClient) -> None:
        self._uow = uow
        self._agents = agents

    async def list_rules(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> list[MemoryRuleData]:
        await self._ensure_discipline(teacher_id, discipline_id)
        rules = await self._agents.list_memory_rules(teacher_id, discipline_id)
        # Copies of published requirements made by the old publish sync are not rules the teacher saved.
        return [r for r in rules if not (r.source_ref or "").startswith(LEGACY_REQUIREMENT_PREFIX)]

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

    async def _ensure_discipline(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> None:
        if not await self._uow.teaching_loads.teaches_discipline(teacher_id, discipline_id):
            raise AccessDeniedError("memory.discipline.forbidden", "Нет доступа к дисциплине")
