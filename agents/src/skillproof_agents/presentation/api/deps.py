"""Request-level dependencies: service token, Idempotency-Key, container access."""

import hmac
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status

from skillproof_agents.config import Settings


async def resolve[T](request: Request, kind: type[T]) -> T:
    result: T = await request.app.state.dishka_container.get(kind)
    return result


async def require_service_token(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    settings = await resolve(request, Settings)
    expected = settings.agents_service_token.get_secret_value()
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "auth.invalid_service_token", "detail": "Неверный сервисный токен"},
        )


async def idempotency_key(
    key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=300)] = None,
) -> str:
    if not key or not key.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "idempotency_key.required", "detail": "Нужен заголовок Idempotency-Key"},
        )
    return key.strip()


ServiceAuth = Depends(require_service_token)
IdempotencyKey = Annotated[str, Depends(idempotency_key)]
