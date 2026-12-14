from typing import Annotated

import structlog
from dishka import AsyncContainer
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from skillproof.application.interfaces.security import AccessClaims, TokenService
from skillproof.domain.common.errors import AccessDeniedError, AuthenticationError
from skillproof.domain.identity.entities import Role

bearer_scheme = HTTPBearer(auto_error=False, description="Access-токен из `/api/auth/login` или `/api/auth/refresh`")


async def current_actor(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> AccessClaims:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("auth.token.missing", "Требуется вход")
    container: AsyncContainer = request.state.dishka_container
    tokens: TokenService = await container.get(TokenService)
    claims = tokens.decode_access(credentials.credentials)
    structlog.contextvars.bind_contextvars(user_id=str(claims.user_id), role=claims.role.value)
    return claims


async def current_teacher(actor: Annotated[AccessClaims, Depends(current_actor)]) -> AccessClaims:
    if actor.role is not Role.TEACHER:
        raise AccessDeniedError("access.teacher_only", "Доступно только преподавателю")
    return actor


async def current_student(actor: Annotated[AccessClaims, Depends(current_actor)]) -> AccessClaims:
    if actor.role is not Role.STUDENT:
        raise AccessDeniedError("access.student_only", "Доступно только студенту")
    return actor


Actor = Annotated[AccessClaims, Depends(current_actor)]
Teacher = Annotated[AccessClaims, Depends(current_teacher)]
Student = Annotated[AccessClaims, Depends(current_student)]
