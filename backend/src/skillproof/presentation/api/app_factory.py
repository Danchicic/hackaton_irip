from fastapi import FastAPI

from skillproof.presentation.api.errors import setup_error_handlers
from skillproof.presentation.api.middleware import RequestContextMiddleware
from skillproof.presentation.api.routers import auth, files, health, student, teacher_assignments, teacher_submissions

API_DESCRIPTION = """
SkillProof backend API. Ошибки — Problem Details (RFC 9457) с машинным `code`.
Даты — UTC ISO 8601; отображение — в часовом поясе из `GET /api/me`.
WebSocket `/api/ws` описан в `docs/backend/prd.md`, раздел 6.
"""


def build_api(*, lifespan: object = None) -> FastAPI:
    """FastAPI application without the DI container — enough to render the OpenAPI schema."""
    app = FastAPI(
        title="SkillProof API",
        version="1.0.0",
        description=API_DESCRIPTION,
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
        lifespan=lifespan,  # type: ignore[arg-type]
    )
    setup_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    for router in (
        health.router,
        auth.router,
        files.router,
        teacher_assignments.router,
        teacher_submissions.router,
        student.router,
    ):
        app.include_router(router)
    return app
