"""Domain errors -> JSON problem responses with a machine-readable `code`."""

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from skillproof_agents.application.interfaces.documents import DocumentError
from skillproof_agents.domain.errors import ConflictError, DomainError, InvalidInputError, NotFoundError

_STATUS = {NotFoundError: 404, ConflictError: 409, InvalidInputError: 422}


def problem(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"type": "about:blank", "status": status, "code": code, "detail": detail},
        media_type="application/problem+json",
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
        status = next((s for cls, s in _STATUS.items() if isinstance(exc, cls)), 400)
        return problem(status, exc.code, exc.message)

    @app.exception_handler(DocumentError)
    async def document_error(_: Request, exc: DocumentError) -> JSONResponse:
        return problem(422, exc.code, str(exc))

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        detail: Any = exc.detail
        if isinstance(detail, dict):
            return problem(exc.status_code, str(detail.get("code", "error")), str(detail.get("detail", "")))
        return problem(exc.status_code, "http_error", str(detail))
