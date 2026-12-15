"""Teacher memory: PostgreSQL is the source of truth, Qdrant is a derived index."""

import re
from collections.abc import Sequence
from typing import Any
from uuid import UUID, uuid4

import structlog

from skillproof_agents.application.dto import MemoryRuleCreate, MemoryRuleUpdate
from skillproof_agents.application.interfaces.clock import Clock
from skillproof_agents.application.interfaces.llm import EmbeddingModel
from skillproof_agents.application.interfaces.memory_index import (
    MemoryIndex,
    MemoryIndexUnavailableError,
)
from skillproof_agents.application.interfaces.uow import UnitOfWorkFactory
from skillproof_agents.domain.errors import NotFoundError
from skillproof_agents.domain.memory import MemoryRule

logger = structlog.get_logger(__name__)
_WORD = re.compile(r"[\wА-Яа-яЁё]{3,}")


class MemoryService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        index: MemoryIndex,
        embeddings: EmbeddingModel,
        clock: Clock,
    ) -> None:
        self._uow = uow_factory
        self._index = index
        self._embeddings = embeddings
        self._clock = clock

    async def create(self, data: MemoryRuleCreate) -> tuple[MemoryRule, bool]:
        """Idempotent by source_ref within the teacher and discipline."""
        async with self._uow() as uow:
            if data.source_ref:
                existing = await uow.memory_rules.get_by_source_ref(
                    data.teacher_id, data.discipline_id, data.source_ref
                )
                if existing is not None:
                    return existing, False
            now = self._clock.now()
            rule = MemoryRule(
                id=uuid4(),
                teacher_id=data.teacher_id,
                discipline_id=data.discipline_id,
                text=data.text,
                version=1,
                is_active=True,
                created_at=now,
                updated_at=now,
                source_ref=data.source_ref,
                source=data.source,
            )
            await uow.memory_rules.add(rule)
            await uow.commit()
        await self._sync(rule)
        return rule, True

    async def list_rules(
        self, teacher_id: str, discipline_id: str, *, include_inactive: bool = False
    ) -> Sequence[MemoryRule]:
        async with self._uow() as uow:
            return await uow.memory_rules.list(teacher_id, discipline_id, include_inactive=include_inactive)

    async def _owned(self, rule_id: UUID, teacher_id: str, discipline_id: str) -> MemoryRule:
        async with self._uow() as uow:
            rule = await uow.memory_rules.get(rule_id)
        if rule is None or rule.teacher_id != teacher_id or rule.discipline_id != discipline_id:
            raise NotFoundError("Правило не найдено", code="memory_rule.not_found")
        return rule

    async def get(self, rule_id: UUID, teacher_id: str, discipline_id: str) -> MemoryRule:
        return await self._owned(rule_id, teacher_id, discipline_id)

    async def update(self, rule_id: UUID, teacher_id: str, discipline_id: str, data: MemoryRuleUpdate) -> MemoryRule:
        rule = await self._owned(rule_id, teacher_id, discipline_id)
        changed = False
        if data.text is not None and data.text != rule.text:
            rule.text = data.text
            changed = True
        if data.is_active is not None and data.is_active != rule.is_active:
            rule.is_active = data.is_active
            changed = True
        if not changed:
            return rule
        rule.version += 1
        rule.updated_at = self._clock.now()
        async with self._uow() as uow:
            await uow.memory_rules.update(rule)
            await uow.commit()
        await self._sync(rule)
        return rule

    async def delete(self, rule_id: UUID, teacher_id: str, discipline_id: str) -> None:
        await self._owned(rule_id, teacher_id, discipline_id)
        async with self._uow() as uow:
            await uow.memory_rules.delete(rule_id)
            await uow.commit()
        try:
            await self._index.delete(rule_id)
        except MemoryIndexUnavailableError:
            # Search verifies hits against PostgreSQL, so a stale point is harmless.
            logger.warning("memory_index_delete_failed", rule_id=str(rule_id))

    async def _sync(self, rule: MemoryRule) -> bool:
        """Update the index after the PostgreSQL commit; failures are retried by resync."""
        try:
            if rule.is_active:
                vector = await self._embeddings.embed_query(rule.text)
                await self._index.upsert(rule, vector)
            else:
                await self._index.delete(rule.id)
        except MemoryIndexUnavailableError:
            logger.warning("memory_index_sync_failed", rule_id=str(rule.id))
            return False
        async with self._uow() as uow:
            await uow.memory_rules.set_indexed_version(rule.id, rule.version)
            await uow.commit()
        rule.indexed_version = rule.version
        return True

    async def resync(self, limit: int = 100) -> int:
        async with self._uow() as uow:
            pending = await uow.memory_rules.list_needing_index(limit)
        synced = 0
        for rule in pending:
            if await self._sync(rule):
                synced += 1
            else:
                break
        return synced

    async def reindex_all(self) -> int:
        await self._index.recreate()
        async with self._uow() as uow:
            rules = await uow.memory_rules.list_all_active()
        count = 0
        for rule in rules:
            if await self._sync(rule):
                count += 1
        return count

    async def rules_for_context(self, teacher_id: str, discipline_id: str, limit: int = 200) -> list[dict[str, Any]]:
        """Explicit discipline rules of this teacher; legacy requirement copies are not rules."""
        rules = [r for r in await self.list_rules(teacher_id, discipline_id) if not r.is_legacy_requirement_copy]
        return [_public(r) for r in rules[:limit]]

    async def search(self, teacher_id: str, discipline_id: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Semantic search with mandatory filters; falls back to PostgreSQL if Qdrant is down."""
        try:
            vector = await self._embeddings.embed_query(query)
            hits = await self._index.search(
                teacher_id=teacher_id, discipline_id=discipline_id, vector=vector, limit=limit * 2
            )
        except MemoryIndexUnavailableError:
            logger.warning("memory_search_degraded", teacher_id=teacher_id)
            return await self._keyword_fallback(teacher_id, discipline_id, query, limit)
        async with self._uow() as uow:
            rules = {r.id: r for r in await uow.memory_rules.get_many([h.rule_id for h in hits])}
        result: list[dict[str, Any]] = []
        for hit in hits:
            rule = rules.get(hit.rule_id)
            # Stale or foreign points are dropped: version and ownership come from PostgreSQL.
            if (
                rule is None
                or rule.is_legacy_requirement_copy
                or not rule.is_active
                or rule.version != hit.version
                or rule.teacher_id != teacher_id
                or rule.discipline_id != discipline_id
            ):
                continue
            result.append({**_public(rule), "score": round(hit.score, 4)})
            if len(result) >= limit:
                break
        return result

    async def _keyword_fallback(
        self, teacher_id: str, discipline_id: str, query: str, limit: int
    ) -> list[dict[str, Any]]:
        rules = [r for r in await self.list_rules(teacher_id, discipline_id) if not r.is_legacy_requirement_copy]
        words = {w.lower()[:6] for w in _WORD.findall(query)}

        def score(rule: MemoryRule) -> int:
            return sum(1 for w in _WORD.findall(rule.text.lower()) if w[:6] in words)

        ranked = sorted(rules, key=score, reverse=True)
        return [{**_public(r), "score": None} for r in ranked[:limit]]


def _public(rule: MemoryRule) -> dict[str, Any]:
    return {"rule_id": str(rule.id), "text": rule.text, "version": rule.version}
