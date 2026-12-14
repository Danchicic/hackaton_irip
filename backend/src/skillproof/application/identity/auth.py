import uuid
from datetime import timedelta

import structlog

from skillproof.application.dto.identity import AuthTokens
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.security import PasswordHasher, TokenService
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.config import Settings
from skillproof.domain.common.errors import AuthenticationError
from skillproof.domain.common.ids import new_id
from skillproof.domain.identity.entities import RefreshToken, User

logger = structlog.get_logger()

# Two refreshes with the same cookie within this window (page reload, React StrictMode) are a race,
# not a token theft: the second one gets a new access token and the cookie set by the first one stays.
REFRESH_RACE_GRACE = timedelta(seconds=20)


class AuthService:
    def __init__(
        self, uow: UnitOfWork, hasher: PasswordHasher, tokens: TokenService, clock: Clock, settings: Settings
    ) -> None:
        self._uow = uow
        self._hasher = hasher
        self._tokens = tokens
        self._clock = clock
        self._settings = settings

    async def login(self, login: str, password: str) -> AuthTokens:
        user = await self._uow.users.get_by_login(login.strip())
        if user is None or not user.is_active or not self._hasher.verify(user.password_hash, password):
            logger.info("login_failed")
            raise AuthenticationError("auth.invalid_credentials", "Неверный логин или пароль")
        tokens, _ = self._issue(user, family_id=new_id())
        await self._uow.commit()
        logger.info("login_succeeded", user_id=str(user.id))
        return tokens

    async def refresh(self, refresh_token: str | None) -> AuthTokens:
        if not refresh_token:
            raise AuthenticationError("auth.refresh.missing", "Нужен вход")
        now = self._clock.now()
        stored = await self._uow.refresh_tokens.get_by_hash(self._tokens.hash_refresh_token(refresh_token))
        if stored is None:
            raise AuthenticationError("auth.refresh.invalid", "Нужен вход")
        user = await self._uow.users.get(stored.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("auth.refresh.invalid", "Нужен вход")
        if stored.revoked_at is not None:
            if stored.replaced_by is not None and now - stored.revoked_at <= REFRESH_RACE_GRACE:
                access = self._tokens.issue_access(user.id, user.role)
                return AuthTokens(access.token, access.expires_in, refresh_token="", refresh_expires_in=0)
            await self._uow.refresh_tokens.revoke_family(stored.family_id, now)
            await self._uow.commit()
            logger.warning("refresh_token_reused", user_id=str(user.id))
            raise AuthenticationError("auth.refresh.reused", "Сессия отозвана, войдите заново")
        if stored.expires_at <= now:
            raise AuthenticationError("auth.refresh.expired", "Сессия истекла")
        tokens, new_token_id = self._issue(user, family_id=stored.family_id)
        stored.revoked_at = now
        stored.replaced_by = new_token_id
        await self._uow.commit()
        return tokens

    async def logout(self, refresh_token: str | None) -> None:
        if not refresh_token:
            return
        stored = await self._uow.refresh_tokens.get_by_hash(self._tokens.hash_refresh_token(refresh_token))
        if stored is not None:
            await self._uow.refresh_tokens.revoke_family(stored.family_id, self._clock.now())
            await self._uow.commit()

    def _issue(self, user: User, family_id: uuid.UUID) -> tuple[AuthTokens, uuid.UUID]:
        access = self._tokens.issue_access(user.id, user.role)
        raw = self._tokens.new_refresh_token()
        ttl = timedelta(days=self._settings.refresh_token_ttl_days)
        token = RefreshToken(
            user_id=user.id,
            token_hash=self._tokens.hash_refresh_token(raw),
            family_id=family_id,
            expires_at=self._clock.now() + ttl,
        )
        self._uow.refresh_tokens.add(token)
        return AuthTokens(access.token, access.expires_in, raw, int(ttl.total_seconds())), token.id
