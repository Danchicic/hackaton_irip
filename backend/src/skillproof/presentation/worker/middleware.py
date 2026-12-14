from typing import Any

import structlog
from taskiq import TaskiqMessage, TaskiqMiddleware, TaskiqResult

logger = structlog.get_logger()


class LoggingMiddleware(TaskiqMiddleware):
    """Binds ``task_name``, ``task_id`` and ``request_id`` (from the labels set at enqueue time)."""

    async def pre_execute(self, message: TaskiqMessage) -> TaskiqMessage:
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            task_name=message.task_name,
            task_id=message.task_id,
            request_id=message.labels.get("request_id") or None,
        )
        return message

    async def post_execute(self, message: TaskiqMessage, result: TaskiqResult[Any]) -> None:
        if result.is_err:
            logger.error("task_failed", error=str(result.error)[:300])
        structlog.contextvars.clear_contextvars()
