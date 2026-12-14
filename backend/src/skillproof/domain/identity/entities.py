import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from skillproof.domain.common.ids import new_id


class Role(StrEnum):
    TEACHER = "teacher"
    STUDENT = "student"


@dataclass(eq=False, kw_only=True)
class User:
    login: str
    password_hash: str
    full_name: str
    short_name: str
    role: Role
    group_id: uuid.UUID | None = None
    is_active: bool = True
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class RefreshToken:
    user_id: uuid.UUID
    token_hash: str
    family_id: uuid.UUID
    expires_at: datetime
    revoked_at: datetime | None = None
    replaced_by: uuid.UUID | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def is_usable(self, now: datetime) -> bool:
        return self.revoked_at is None and self.expires_at > now
