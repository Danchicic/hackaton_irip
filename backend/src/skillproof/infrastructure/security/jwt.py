import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt

from skillproof.application.interfaces.security import AccessClaims, IssuedAccessToken, SandboxClaims, TokenService
from skillproof.config import Settings
from skillproof.domain.common.errors import AuthenticationError
from skillproof.domain.identity.entities import Role

ACCESS_AUDIENCE = "skillproof-api"
SANDBOX_AUDIENCE = "sandbox-gateway"


class JwtTokenService(TokenService):
    def __init__(self, settings: Settings) -> None:
        self._secret = settings.jwt_secret
        self._algorithm = settings.jwt_algorithm
        self._access_ttl = settings.access_token_ttl_s

    def issue_access(self, user_id: uuid.UUID, role: Role) -> IssuedAccessToken:
        now = datetime.now(UTC)
        payload = {
            "sub": str(user_id),
            "role": role.value,
            "aud": ACCESS_AUDIENCE,
            "iat": now,
            "exp": now + timedelta(seconds=self._access_ttl),
        }
        return IssuedAccessToken(jwt.encode(payload, self._secret, algorithm=self._algorithm), self._access_ttl)

    def decode_access(self, token: str) -> AccessClaims:
        try:
            payload = jwt.decode(token, self._secret, algorithms=[self._algorithm], audience=ACCESS_AUDIENCE)
            return AccessClaims(user_id=uuid.UUID(payload["sub"]), role=Role(payload["role"]))
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("auth.token.expired", "Токен истёк") from exc
        except (jwt.InvalidTokenError, KeyError, ValueError) as exc:
            raise AuthenticationError("auth.token.invalid", "Недействительный токен") from exc

    def new_refresh_token(self) -> str:
        return secrets.token_urlsafe(48)

    def hash_refresh_token(self, token: str) -> str:
        return hashlib.sha256(token.encode()).hexdigest()

    def issue_sandbox_token(self, sandbox_id: uuid.UUID, attempt_id: uuid.UUID, ttl: timedelta) -> str:
        now = datetime.now(UTC)
        payload = {
            "sub": str(sandbox_id),
            "attempt_id": str(attempt_id),
            "aud": SANDBOX_AUDIENCE,
            "iat": now,
            "exp": now + ttl,
        }
        return jwt.encode(payload, self._secret, algorithm=self._algorithm)

    def decode_sandbox_token(self, token: str) -> SandboxClaims:
        try:
            payload = jwt.decode(token, self._secret, algorithms=[self._algorithm], audience=SANDBOX_AUDIENCE)
            return SandboxClaims(sandbox_id=uuid.UUID(payload["sub"]), attempt_id=uuid.UUID(payload["attempt_id"]))
        except (jwt.InvalidTokenError, KeyError, ValueError) as exc:
            raise AuthenticationError("sandbox.token.invalid", "Токен песочницы недействителен или истёк") from exc
