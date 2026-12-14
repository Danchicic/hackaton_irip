"""``/api/ws``: auth → subscribe/unsubscribe → events (section 6)."""

import asyncio
import uuid
from typing import Any

import structlog
from dishka import AsyncContainer
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from skillproof.application.interfaces.queries import ChannelAccessQueries
from skillproof.application.interfaces.security import TokenService
from skillproof.domain.common.errors import AuthenticationError
from skillproof.presentation.ws.hub import Connection, ConnectionHub

logger = structlog.get_logger()
router = APIRouter()

AUTH_TIMEOUT_S = 10
CHANNEL_KINDS = {"submission", "chat", "assignment"}


def _parse_channel(channel: object) -> tuple[str, uuid.UUID] | None:
    if not isinstance(channel, str) or ":" not in channel:
        return None
    kind, _, raw = channel.partition(":")
    if kind not in CHANNEL_KINDS:
        return None
    try:
        return kind, uuid.UUID(raw)
    except ValueError:
        return None


async def _error(connection: Connection, code: str, detail: str) -> None:
    await connection.send({"type": "error", "code": code, "detail": detail})


@router.websocket("/api/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    container: AsyncContainer = websocket.app.state.dishka_container
    hub = await container.get(ConnectionHub)
    tokens = await container.get(TokenService)
    await websocket.accept()
    connection = Connection(websocket)
    structlog.contextvars.bind_contextvars(ws_connection_id=connection.id)
    hub.add(connection)
    try:
        try:
            first = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT_S)
        except TimeoutError:
            await _error(connection, "ws.auth.timeout", "Нет сообщения auth в течение 10 секунд")
            await websocket.close(code=4401)
            return
        if not await _authenticate(connection, tokens, first):
            await websocket.close(code=4401)
            return
        logger.info("ws_connected")
        while True:
            message = await websocket.receive_json()
            await _handle(connection, container, tokens, message)
    except WebSocketDisconnect:
        pass
    except ValueError:
        await websocket.close(code=1003)
    finally:
        hub.remove(connection)
        logger.info("ws_disconnected")
        structlog.contextvars.unbind_contextvars("ws_connection_id", "user_id", "role")


async def _authenticate(connection: Connection, tokens: TokenService, message: Any) -> bool:
    if not isinstance(message, dict) or message.get("type") != "auth" or not message.get("token"):
        await _error(connection, "ws.auth.required", "Первым сообщением должен быть auth")
        return False
    try:
        claims = tokens.decode_access(str(message["token"]))
    except AuthenticationError as exc:
        await _error(connection, exc.code, exc.detail)
        return False
    if connection.claims is not None and connection.claims.user_id != claims.user_id:
        await _error(connection, "ws.auth.user_changed", "Токен другого пользователя")
        return False
    connection.claims = claims
    structlog.contextvars.bind_contextvars(user_id=str(claims.user_id), role=claims.role.value)
    return True


async def _handle(connection: Connection, container: AsyncContainer, tokens: TokenService, message: Any) -> None:
    if not isinstance(message, dict):
        await _error(connection, "ws.message.invalid", "Ожидается JSON-объект")
        return
    kind = message.get("type")
    if kind == "ping":
        await connection.send({"type": "pong"})
    elif kind == "auth":
        if not await _authenticate(connection, tokens, message):
            await connection.websocket.close(code=4401)
    elif kind == "subscribe":
        await _subscribe(connection, container, message.get("channel"))
    elif kind == "unsubscribe":
        connection.channels.discard(str(message.get("channel")))
        await connection.send({"type": "unsubscribed", "channel": message.get("channel")})
    else:
        await _error(connection, "ws.message.unknown", "Неизвестный тип сообщения")


async def _subscribe(connection: Connection, container: AsyncContainer, channel: Any) -> None:
    parsed = _parse_channel(channel)
    if parsed is None or connection.claims is None:
        await _error(connection, "ws.channel.invalid", "Неизвестный канал")
        return
    kind, object_id = parsed
    async with container() as request_container:
        access = await request_container.get(ChannelAccessQueries)
        allowed = await access.can_subscribe(connection.claims.user_id, connection.claims.role, kind, object_id)
    if not allowed:
        logger.info("ws_subscribe_denied", channel=channel)
        await _error(connection, "ws.channel.forbidden", "Нет доступа к каналу")
        return
    connection.channels.add(str(channel))
    await connection.send({"type": "subscribed", "channel": channel})
