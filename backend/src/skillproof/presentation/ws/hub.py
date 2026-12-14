"""In-process registry of WebSocket connections. Events arrive from Redis pub/sub (section 6)."""

import asyncio
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

import structlog
from fastapi import WebSocket
from redis.asyncio import Redis

from skillproof.application.interfaces.security import AccessClaims
from skillproof.application.submissions.common import AUDIENCE_KEY
from skillproof.domain.identity.entities import Role
from skillproof.infrastructure.events.redis_publisher import WS_EVENTS_CHANNEL

logger = structlog.get_logger()


@dataclass(eq=False)
class Connection:
    websocket: WebSocket
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    claims: AccessClaims | None = None
    channels: set[str] = field(default_factory=set)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def send(self, message: dict[str, Any]) -> None:
        async with self.lock:
            await self.websocket.send_json(message)


class ConnectionHub:
    def __init__(self) -> None:
        self._connections: set[Connection] = set()

    def add(self, connection: Connection) -> None:
        self._connections.add(connection)

    def remove(self, connection: Connection) -> None:
        self._connections.discard(connection)

    async def dispatch(self, message: dict[str, Any]) -> None:
        channel = message.get("channel")
        data = dict(message.get("data") or {})
        audience = data.pop(AUDIENCE_KEY, None)
        outgoing = {"type": "event", **message, "data": data}
        for connection in list(self._connections):
            if channel not in connection.channels or connection.claims is None:
                continue
            if audience == "teacher" and connection.claims.role is not Role.TEACHER:
                continue
            try:
                await connection.send(outgoing)
            except Exception:  # noqa: BLE001 - a dead socket is cleaned up by its own handler
                logger.debug("ws_send_failed", ws_connection_id=connection.id)

    async def listen(self, redis: Redis) -> None:
        """Forward events published by any process to local connections. Runs for the app lifetime."""
        while True:
            try:
                async with redis.pubsub() as pubsub:
                    await pubsub.subscribe(WS_EVENTS_CHANNEL)
                    logger.info("ws_redis_subscribed")
                    async for item in pubsub.listen():
                        if item.get("type") != "message":
                            continue
                        try:
                            message = json.loads(item["data"])
                        except TypeError, ValueError:
                            continue
                        await self.dispatch(message)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - reconnect to Redis
                logger.warning("ws_redis_listener_failed", error_type=type(exc).__name__)
                await asyncio.sleep(1)
