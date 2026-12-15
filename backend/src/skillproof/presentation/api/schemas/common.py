import uuid
from datetime import date
from typing import Any

from pydantic import Field

from skillproof.presentation.api.schemas.base import Schema


class FieldError(Schema):
    field: str = Field(description="Имя поля запроса, например `deadline_date` или `body.requirements.0.text`")
    message: str
    code: str


class ProblemDetails(Schema):
    """RFC 9457 Problem Details. `code` — машинный код ошибки."""

    type: str = "about:blank"
    title: str
    status: int
    detail: str | None = None
    code: str
    errors: list[FieldError] | None = None


class NamedRef(Schema):
    id: uuid.UUID
    name: str


class GroupWithCount(Schema):
    id: uuid.UUID
    name: str
    students_count: int


class SemesterInfo(Schema):
    id: uuid.UUID
    name: str
    starts_on: date
    ends_on: date


class FileInfo(Schema):
    id: uuid.UUID
    original_name: str
    content_type: str
    size_bytes: int
    page_count: int | None = Field(description="Число страниц; `null`, пока не известно")
    sha256: str = Field(description="SHA-256 содержимого; для архива работы — идентификатор версии исходников")


class PersonRef(Schema):
    id: uuid.UUID
    full_name: str
    short_name: str


class HealthStatus(Schema):
    status: str
    components: dict[str, str]


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ProblemDetails, "description": text}
    for status, text in {
        400: "Bad request",
        401: "Not authenticated",
        403: "Forbidden",
        404: "Not found",
        409: "Conflict",
        422: "Validation error",
    }.items()
}
