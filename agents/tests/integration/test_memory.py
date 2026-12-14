"""Teacher memory: Qdrant filters by teacher and discipline, PostgreSQL is the source of truth."""

from typing import Any
from uuid import UUID

from dishka import AsyncContainer

from skillproof_agents.application.dto import MemoryRuleCreate, MemoryRuleUpdate
from skillproof_agents.application.interfaces.clock import Clock
from skillproof_agents.application.interfaces.llm import EmbeddingModel
from skillproof_agents.application.interfaces.memory_index import MemoryHit, MemoryIndex, MemoryIndexUnavailableError
from skillproof_agents.application.interfaces.uow import UnitOfWorkFactory
from skillproof_agents.application.memory.service import MemoryService
from skillproof_agents.domain.memory import MemoryRule


class DownIndex(MemoryIndex):
    async def ensure_collection(self) -> None:
        raise MemoryIndexUnavailableError("down")

    async def upsert(self, rule: MemoryRule, vector: list[float]) -> None:
        raise MemoryIndexUnavailableError("down")

    async def delete(self, rule_id: UUID) -> None:
        raise MemoryIndexUnavailableError("down")

    async def search(self, *args: Any, **kwargs: Any) -> list[MemoryHit]:
        raise MemoryIndexUnavailableError("down")

    async def recreate(self) -> None:
        raise MemoryIndexUnavailableError("down")

    async def health(self) -> bool:
        return False


async def test_search_is_filtered_and_follows_postgres_versions(container: AsyncContainer) -> None:
    memory = await container.get(MemoryService)
    own, _ = await memory.create(
        MemoryRuleCreate(teacher_id="mt-1", discipline_id="md-1", text="Пароли хранить только в виде хеша")
    )
    await memory.create(MemoryRuleCreate(teacher_id="mt-2", discipline_id="md-1", text="Пароли хранить в bcrypt"))
    await memory.create(MemoryRuleCreate(teacher_id="mt-1", discipline_id="md-2", text="Пароли не логировать"))

    hits = await memory.search("mt-1", "md-1", "хранение паролей")
    assert [h["rule_id"] for h in hits] == [str(own.id)]

    updated = await memory.update(own.id, "mt-1", "md-1", MemoryRuleUpdate(text="Пароли хранить через argon2"))
    assert updated.version == 2
    hits = await memory.search("mt-1", "md-1", "хранение паролей")
    assert hits[0]["text"] == "Пароли хранить через argon2" and hits[0]["version"] == 2

    await memory.update(own.id, "mt-1", "md-1", MemoryRuleUpdate(is_active=False))
    assert await memory.search("mt-1", "md-1", "хранение паролей") == []


async def test_qdrant_down_falls_back_to_postgres(container: AsyncContainer) -> None:
    memory = MemoryService(
        await container.get(UnitOfWorkFactory),
        DownIndex(),
        await container.get(EmbeddingModel),
        await container.get(Clock),
    )
    rule, _ = await memory.create(
        MemoryRuleCreate(teacher_id="mt-3", discipline_id="md-1", text="Не возвращать хеш пароля в ответах API")
    )
    assert rule.indexed_version is None or rule.indexed_version < rule.version
    hits = await memory.search("mt-3", "md-1", "хеш пароля")
    assert [h["rule_id"] for h in hits] == [str(rule.id)]
