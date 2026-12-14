"""API entry point: ``uvicorn skillproof.main:app``."""

import asyncio
import contextlib
from collections.abc import AsyncIterator

from dishka import AsyncContainer
from dishka.integrations.fastapi import FastapiProvider, setup_dishka
from fastapi import FastAPI
from redis.asyncio import Redis
from taskiq import AsyncBroker

from skillproof.config import Environment, SandboxProviderSetting, Settings, get_settings
from skillproof.infrastructure.db.mapping import map_entities
from skillproof.infrastructure.logging import configure_logging
from skillproof.ioc import build_container
from skillproof.presentation.api.app_factory import build_api
from skillproof.presentation.internal.router import router as internal_router
from skillproof.presentation.ws.endpoint import router as ws_router
from skillproof.presentation.ws.hub import ConnectionHub


def create_app(
    settings: Settings | None = None, container: AsyncContainer | None = None, *, listen_events: bool = True
) -> FastAPI:
    settings = settings or get_settings()
    if settings.env is Environment.PRODUCTION and settings.sandbox_provider is SandboxProviderSetting.LOCAL_DOCKER:
        raise RuntimeError("LocalDockerSandboxProvider is not allowed in production (section 7.1)")
    configure_logging(settings.log_format, settings.log_level)
    map_entities()
    container = container or build_container(FastapiProvider(), settings=settings)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        broker = await container.get(AsyncBroker)
        if not broker.is_worker_process:
            await broker.startup()
        listener: asyncio.Task[None] | None = None
        if listen_events:
            hub = await container.get(ConnectionHub)
            listener = asyncio.create_task(hub.listen(await container.get(Redis)))
        try:
            yield
        finally:
            if listener is not None:
                listener.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await listener
            await broker.shutdown()
            await container.close()

    app = build_api(lifespan=lifespan)
    app.include_router(ws_router)
    app.include_router(internal_router)
    setup_dishka(container, app)
    return app


def __getattr__(name: str) -> FastAPI:
    # Lazy ``app`` so importing the module (tests, OpenAPI) does not build the container.
    if name == "app":
        return create_app()
    raise AttributeError(name)
