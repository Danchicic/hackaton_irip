import uuid

from pydantic import Field

from skillproof.domain.identity.entities import Role
from skillproof.presentation.api.schemas.base import RequestSchema, Schema
from skillproof.presentation.api.schemas.common import NamedRef, SemesterInfo


class LoginRequest(RequestSchema):
    login: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class TokenResponse(Schema):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Срок жизни access-токена в секундах")


class Me(Schema):
    id: uuid.UUID
    login: str
    full_name: str
    short_name: str
    role: Role
    group: NamedRef | None = Field(description="Группа студента; `null` у преподавателя")
    semester: SemesterInfo | None
    timezone: str = Field(description="Часовой пояс отображения дат (`APP_TIMEZONE`)")
