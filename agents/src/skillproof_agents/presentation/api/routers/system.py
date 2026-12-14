"""/documents/inspect and /health."""

from typing import Any

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from skillproof_agents.application.documents.service import DocumentService
from skillproof_agents.application.dto import DocumentInspectRequest
from skillproof_agents.application.interfaces.llm import ChatModelFactory
from skillproof_agents.application.interfaces.memory_index import MemoryIndex
from skillproof_agents.config import Settings
from skillproof_agents.presentation.api.deps import ServiceAuth

documents_router = APIRouter(tags=["documents"], dependencies=[ServiceAuth], route_class=DishkaRoute)
health_router = APIRouter(tags=["health"], route_class=DishkaRoute)


@documents_router.post("/documents/inspect")
async def inspect_document(body: DocumentInspectRequest, documents: FromDishka[DocumentService]) -> dict[str, Any]:
    return await documents.inspect(body)


@health_router.get("/health")
async def health(
    engine: FromDishka[AsyncEngine],
    index: FromDishka[MemoryIndex],
    models: FromDishka[ChatModelFactory],
    settings: FromDishka[Settings],
) -> JSONResponse:
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        database = True
    except Exception:  # noqa: BLE001 - health reports, it does not raise
        database = False
    qdrant = await index.health()
    llm = await models.health()
    state = "ok" if database and qdrant and llm else ("degraded" if database else "down")
    return JSONResponse(
        status_code=200 if database else 503,
        content={
            "status": state,
            "checks": {"database": database, "qdrant": qdrant, "llm": llm},
            "llm_provider": settings.llm_provider,
            "model": models.model_name,
            "sandbox_client": settings.sandbox_client,
        },
    )
