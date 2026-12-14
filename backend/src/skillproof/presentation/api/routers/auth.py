from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Cookie, Response, status

from skillproof.application.identity.auth import AuthService
from skillproof.application.interfaces.queries import IdentityQueries
from skillproof.config import Settings
from skillproof.presentation.api.deps import Actor
from skillproof.presentation.api.schemas.auth import LoginRequest, Me, TokenResponse
from skillproof.presentation.api.schemas.common import ERROR_RESPONSES

REFRESH_COOKIE = "skillproof_refresh"
REFRESH_COOKIE_PATH = "/api/auth"

router = APIRouter(prefix="/api", tags=["auth"], route_class=DishkaRoute, responses=ERROR_RESPONSES)


def _set_refresh_cookie(response: Response, token: str, max_age: int, settings: Settings) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=max_age,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


@router.post("/auth/login", operation_id="login", summary="Вход по логину и паролю")
async def login(
    body: LoginRequest, response: Response, auth: FromDishka[AuthService], settings: FromDishka[Settings]
) -> TokenResponse:
    tokens = await auth.login(body.login, body.password)
    _set_refresh_cookie(response, tokens.refresh_token, tokens.refresh_expires_in, settings)
    return TokenResponse(access_token=tokens.access_token, expires_in=tokens.expires_in)


@router.post(
    "/auth/refresh",
    operation_id="refreshToken",
    summary="Ротация refresh-токена из cookie, новый access-токен",
)
async def refresh(
    response: Response,
    auth: FromDishka[AuthService],
    settings: FromDishka[Settings],
    skillproof_refresh: Annotated[str | None, Cookie()] = None,
) -> TokenResponse:
    tokens = await auth.refresh(skillproof_refresh)
    if tokens.refresh_token:
        _set_refresh_cookie(response, tokens.refresh_token, tokens.refresh_expires_in, settings)
    return TokenResponse(access_token=tokens.access_token, expires_in=tokens.expires_in)


@router.post(
    "/auth/logout", operation_id="logout", status_code=status.HTTP_204_NO_CONTENT, summary="Выход, cookie очищается"
)
async def logout(
    response: Response,
    auth: FromDishka[AuthService],
    settings: FromDishka[Settings],
    skillproof_refresh: Annotated[str | None, Cookie()] = None,
) -> None:
    await auth.logout(skillproof_refresh)
    response.delete_cookie(
        REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, httponly=True, secure=settings.cookie_secure, samesite="strict"
    )


@router.get("/me", operation_id="getMe", summary="Профиль текущего пользователя")
async def me(actor: Actor, queries: FromDishka[IdentityQueries]) -> Me:
    return Me.model_validate(await queries.me(actor.user_id))
