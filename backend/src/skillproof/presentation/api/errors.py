"""Domain errors → RFC 9457 Problem Details with a machine ``code``."""

from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from skillproof.domain.common import errors as e

logger = structlog.get_logger()

PROBLEM_JSON = "application/problem+json"

_STATUS_BY_ERROR: list[tuple[type[e.DomainError], int]] = [
    (e.NotFoundError, 404),
    (e.AccessDeniedError, 403),
    (e.AuthenticationError, 401),
    (e.ConflictError, 409),
    (e.ValidationError, 422),
    (e.PayloadTooLargeError, 413),
    (e.UnsupportedMediaTypeError, 415),
    (e.GoneError, 410),
    (e.NotReadyError, 503),
    (e.ExternalServiceError, 502),
]


def status_for(error: e.DomainError) -> int:
    for cls, status in _STATUS_BY_ERROR:
        if isinstance(error, cls):
            return status
    return 400


def problem(
    status: int, code: str, detail: str | None = None, errors: list[dict[str, str]] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": HTTPStatus(status).phrase,
        "status": status,
        "detail": detail,
        "code": code,
    }
    if errors is not None:
        body["errors"] = errors
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


async def domain_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, e.DomainError)
    status = status_for(exc)
    errors = None
    if isinstance(exc, e.ValidationError) and exc.fields:
        errors = [{"field": name, "message": msg, "code": msg} for name, msg in exc.fields.items()]
    if status >= 500:
        logger.warning("request_failed_upstream", code=exc.code)
    return problem(status, exc.code, exc.detail, errors)


async def validation_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = []
    for err in exc.errors():
        loc = [str(part) for part in err.get("loc", ()) if part not in {"body", "query", "path"}]
        errors.append({"field": ".".join(loc), "message": str(err.get("msg", "")), "code": str(err.get("type", ""))})
    return problem(422, "validation.failed", "Ошибка в полях запроса", errors)


async def http_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
    return problem(exc.status_code, code, str(exc.detail))


async def unhandled_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.error("request_crashed", error_type=type(exc).__name__, exc_info=exc)
    return problem(500, "internal_error", "Внутренняя ошибка сервера")


def setup_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(e.DomainError, domain_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, http_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)
