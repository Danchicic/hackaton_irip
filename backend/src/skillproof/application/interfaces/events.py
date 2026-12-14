from abc import ABC, abstractmethod
from typing import Any


class EventPublisher(ABC):
    """Publishes WebSocket events to every API process (section 6)."""

    @abstractmethod
    async def publish(self, channel: str, event: str, data: dict[str, Any]) -> None: ...


def submission_channel(submission_id: object) -> str:
    return f"submission:{submission_id}"


def chat_channel(chat_id: object) -> str:
    return f"chat:{chat_id}"


def assignment_channel(assignment_id: object) -> str:
    return f"assignment:{assignment_id}"
