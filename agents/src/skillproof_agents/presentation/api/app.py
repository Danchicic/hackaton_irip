"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from dishka import AsyncContainer
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from skillproof_agents.application.chats.runner import ChatRunner
from skillproof_agents.application.interfaces.memory_index import MemoryIndex, MemoryIndexUnavailableError
from skillproof_agents.application.interfaces.uow import UnitOfWorkFactory
from skillproof_agents.domain.runs import RunError
from skillproof_agents.presentation.api.errors import install_error_handlers
from skillproof_agents.presentation.api.middleware import RequestContextMiddleware
from skillproof_agents.presentation.api.routers import chats, memory, profile, reviews, system

logger = structlog.get_logger(__name__)


def create_app(container: AsyncContainer) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        uow_factory = await container.get(UnitOfWorkFactory)
        # Chat runs live inside this process; after a restart they cannot continue.
        async with uow_factory() as uow:
            failed = await uow.runs.fail_unfinished_chat_runs(
                RunError("run.service_restarted", "Сервис перезапущен во время ответа")
            )
            await uow.commit()
        if failed:
            logger.warning("chat_runs_failed_on_startup", count=len(failed))
        try:
            await (await container.get(MemoryIndex)).ensure_collection()
        except MemoryIndexUnavailableError:
            logger.warning("memory_index_unavailable_on_startup")
        runner = await container.get(ChatRunner)
        yield
        await runner.shutdown()
        await container.close()

    app = FastAPI(title="SkillProof agents", version="0.1.0", lifespan=lifespan)
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)
    for router in (
        chats.assignment_router,
        chats.assignment_stream_router,
        chats.submission_router,
        chats.submission_stream_router,
        reviews.router,
        memory.router,
        profile.router,
        system.documents_router,
        system.health_router,
    ):
        app.include_router(router)
    setup_dishka(container, app)
    return app
