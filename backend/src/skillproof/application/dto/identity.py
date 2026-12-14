import uuid
from dataclasses import dataclass

from skillproof.application.dto.common import NamedRef, SemesterInfo
from skillproof.domain.identity.entities import Role


@dataclass(frozen=True, slots=True)
class MeDTO:
    id: uuid.UUID
    login: str
    full_name: str
    short_name: str
    role: Role
    group: NamedRef | None
    semester: SemesterInfo | None
    timezone: str


@dataclass(frozen=True, slots=True)
class AuthTokens:
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_in: int
