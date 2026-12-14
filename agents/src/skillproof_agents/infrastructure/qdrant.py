"""Qdrant index of teacher memory. Filters by teacher and discipline are added here."""

import re
from uuid import UUID

from qdrant_client import AsyncQdrantClient
from qdrant_client.http import models as qm
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from skillproof_agents.application.interfaces.memory_index import (
    MemoryHit,
    MemoryIndex,
    MemoryIndexUnavailableError,
)
from skillproof_agents.domain.memory import MemoryRule

_ERRORS = (UnexpectedResponse, ResponseHandlingException, OSError, TimeoutError)


def collection_name(prefix: str, model: str, dimension: int) -> str:
    """A new embedding model gets a new collection (full reindex via CLI)."""
    slug = re.sub(r"[^a-z0-9]+", "_", model.lower()).strip("_")
    return f"{prefix}__{slug}__{dimension}"


class QdrantMemoryIndex(MemoryIndex):
    def __init__(self, client: AsyncQdrantClient, collection: str, dimension: int) -> None:
        self._client = client
        self._collection = collection
        self._dimension = dimension
        self._ready = False

    async def ensure_collection(self) -> None:
        if self._ready:
            return
        try:
            if not await self._client.collection_exists(self._collection):
                await self._create()
        except _ERRORS as exc:
            raise MemoryIndexUnavailableError(str(exc)) from exc
        self._ready = True

    async def _create(self) -> None:
        await self._client.create_collection(
            collection_name=self._collection,
            vectors_config=qm.VectorParams(size=self._dimension, distance=qm.Distance.COSINE),
        )
        for field in ("teacher_id", "discipline_id"):
            await self._client.create_payload_index(
                collection_name=self._collection,
                field_name=field,
                field_schema=qm.PayloadSchemaType.KEYWORD,
            )

    async def recreate(self) -> None:
        try:
            if await self._client.collection_exists(self._collection):
                await self._client.delete_collection(self._collection)
            await self._create()
        except _ERRORS as exc:
            raise MemoryIndexUnavailableError(str(exc)) from exc
        self._ready = True

    async def upsert(self, rule: MemoryRule, vector: list[float]) -> None:
        await self.ensure_collection()
        try:
            await self._client.upsert(
                collection_name=self._collection,
                points=[
                    qm.PointStruct(
                        id=str(rule.id),
                        vector=vector,
                        payload={
                            "rule_id": str(rule.id),
                            "teacher_id": rule.teacher_id,
                            "discipline_id": rule.discipline_id,
                            "version": rule.version,
                        },
                    )
                ],
            )
        except _ERRORS as exc:
            raise MemoryIndexUnavailableError(str(exc)) from exc

    async def delete(self, rule_id: UUID) -> None:
        await self.ensure_collection()
        try:
            await self._client.delete(
                collection_name=self._collection,
                points_selector=qm.PointIdsList(points=[str(rule_id)]),
            )
        except _ERRORS as exc:
            raise MemoryIndexUnavailableError(str(exc)) from exc

    async def search(self, *, teacher_id: str, discipline_id: str, vector: list[float], limit: int) -> list[MemoryHit]:
        await self.ensure_collection()
        query_filter = qm.Filter(
            must=[
                qm.FieldCondition(key="teacher_id", match=qm.MatchValue(value=teacher_id)),
                qm.FieldCondition(key="discipline_id", match=qm.MatchValue(value=discipline_id)),
            ]
        )
        try:
            response = await self._client.query_points(
                collection_name=self._collection,
                query=vector,
                query_filter=query_filter,
                limit=limit,
                with_payload=True,
            )
        except _ERRORS as exc:
            raise MemoryIndexUnavailableError(str(exc)) from exc
        hits: list[MemoryHit] = []
        for point in response.points:
            payload = point.payload or {}
            hits.append(
                MemoryHit(rule_id=UUID(str(point.id)), version=int(payload.get("version", -1)), score=point.score)
            )
        return hits

    async def health(self) -> bool:
        try:
            await self._client.get_collections()
            return True
        except _ERRORS:
            return False
