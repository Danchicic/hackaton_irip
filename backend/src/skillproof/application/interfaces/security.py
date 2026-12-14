import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import timedelta

from skillproof.domain.identity.entities import Role


@dataclass(frozen=True, slots=True)
class AccessClaims:
    user_id: uuid.UUID
    role: Role


@dataclass(frozen=True, slots=True)
class IssuedAccessToken:
    token: str
    expires_in: int


@dataclass(frozen=True, slots=True)
class SandboxClaims:
    sandbox_id: uuid.UUID
    attempt_id: uuid.UUID


class PasswordHasher(ABC):
    @abstractmethod
    def hash(self, password: str) -> str: ...

    @abstractmethod
    def verify(self, password_hash: str, password: str) -> bool: ...


class TokenService(ABC):
    @abstractmethod
    def issue_access(self, user_id: uuid.UUID, role: Role) -> IssuedAccessToken: ...

    @abstractmethod
    def decode_access(self, token: str) -> AccessClaims:
        """Raise ``AuthenticationError`` if the token is invalid or expired."""

    @abstractmethod
    def new_refresh_token(self) -> str:
        """Opaque random refresh token."""

    @abstractmethod
    def hash_refresh_token(self, token: str) -> str: ...

    @abstractmethod
    def issue_sandbox_token(self, sandbox_id: uuid.UUID, attempt_id: uuid.UUID, ttl: timedelta) -> str: ...

    @abstractmethod
    def decode_sandbox_token(self, token: str) -> SandboxClaims:
        """Raise ``AuthenticationError`` if the token is invalid, expired or has a wrong audience."""
