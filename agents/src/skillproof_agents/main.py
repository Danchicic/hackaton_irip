"""ASGI entry point: `uvicorn skillproof_agents.main:app --factory`."""

from fastapi import FastAPI

from skillproof_agents.config import get_settings
from skillproof_agents.infrastructure.logging import configure_logging
from skillproof_agents.ioc import make_container
from skillproof_agents.presentation.api.app import create_app


def app() -> FastAPI:
    settings = get_settings()
    configure_logging(log_format=settings.log_format, level=settings.log_level)
    return create_app(make_container(settings))


def run() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run("skillproof_agents.main:app", factory=True, host="0.0.0.0", port=settings.port, access_log=False)
