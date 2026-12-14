from typing import Any

import structlog
from taskiq import AsyncBroker
from taskiq.kicker import AsyncKicker

from skillproof.application.interfaces.tasks import TaskQueue


class TaskiqTaskQueue(TaskQueue):
    """Enqueues by task name, so infrastructure never imports presentation task modules."""

    def __init__(self, broker: AsyncBroker) -> None:
        self._broker = broker

    async def enqueue(self, task_name: str, **kwargs: Any) -> None:
        request_id = structlog.contextvars.get_contextvars().get("request_id", "")
        kicker: AsyncKicker[Any, Any] = AsyncKicker(task_name=task_name, broker=self._broker, labels={})
        await kicker.with_labels(request_id=str(request_id)).kiq(**kwargs)
