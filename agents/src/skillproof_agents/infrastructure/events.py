"""In-process event bus for chat runs (they execute inside the API process)."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from skillproof_agents.application.interfaces.events import RunEvent, RunEventBus

RETENTION_S = 120.0


@dataclass(slots=True)
class _Stream:
    events: list[RunEvent] = field(default_factory=list)
    closed: bool = False
    changed: asyncio.Event = field(default_factory=asyncio.Event)


class InMemoryRunEventBus(RunEventBus):
    def __init__(self) -> None:
        self._streams: dict[UUID, _Stream] = {}

    def open(self, run_id: UUID) -> None:
        self._streams.setdefault(run_id, _Stream())

    def is_open(self, run_id: UUID) -> bool:
        return run_id in self._streams

    def publish(self, run_id: UUID, event: str, data: dict[str, Any]) -> RunEvent:
        stream = self._streams.setdefault(run_id, _Stream())
        item = RunEvent(seq=len(stream.events), event=event, data=data)
        stream.events.append(item)
        stream.changed.set()
        return item

    def close(self, run_id: UUID) -> None:
        stream = self._streams.get(run_id)
        if stream is None:
            return
        stream.closed = True
        stream.changed.set()
        # Late subscribers within the retention window still get the full live history.
        asyncio.get_running_loop().call_later(RETENTION_S, self._streams.pop, run_id, None)

    async def subscribe(self, run_id: UUID) -> AsyncIterator[RunEvent]:
        stream = self._streams.get(run_id)
        if stream is None:
            return
        position = 0
        while True:
            while position < len(stream.events):
                yield stream.events[position]
                position += 1
            if stream.closed:
                return
            stream.changed.clear()
            if position < len(stream.events) or stream.closed:
                continue
            await stream.changed.wait()
