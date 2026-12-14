import json
from datetime import UTC, datetime
from typing import Any

from redis.asyncio import Redis

from skillproof.application.interfaces.events import EventPublisher

WS_EVENTS_CHANNEL = "skillproof:ws-events"


class RedisEventPublisher(EventPublisher):
    """Every API process subscribes to one Redis channel and fans events out to its connections."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def publish(self, channel: str, event: str, data: dict[str, Any]) -> None:
        message = {"channel": channel, "event": event, "data": data, "ts": datetime.now(UTC).isoformat()}
        await self._redis.publish(WS_EVENTS_CHANNEL, json.dumps(message, ensure_ascii=False, default=str))
