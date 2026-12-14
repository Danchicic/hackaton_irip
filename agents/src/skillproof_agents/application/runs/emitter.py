"""Collects run progress and publishes it as SSE events (docs/agents/prd.md, section 8)."""

from typing import Any
from uuid import UUID

from skillproof_agents.application.interfaces.events import RunEventBus


class RunEmitter:
    def __init__(self, run_id: UUID, bus: RunEventBus | None = None) -> None:
        self.run_id = run_id
        self._bus = bus
        self.steps: list[dict[str, Any]] = []
        self.drafts: list[dict[str, Any]] = []
        self._events: list[dict[str, Any]] = []
        self._text: list[str] = []

    def _publish(self, event: str, payload: dict[str, Any]) -> None:
        data = {"run_id": str(self.run_id), **payload}
        if event == "message_delta" and self._events and self._events[-1]["event"] == event:
            # Stored history keeps one coalesced delta; live subscribers get every chunk.
            self._events[-1]["data"]["text"] += payload["text"]
        else:
            self._events.append({"event": event, "data": dict(data)})
        if self._bus is not None:
            self._bus.publish(self.run_id, event, data)

    def started(self) -> None:
        self._publish("run_started", {})

    def step(self, node: str, status: str, summary: str, tool: str | None = None) -> None:
        step = {"node": node, "tool": tool, "status": status, "summary": summary}
        self.steps.append(step)
        self._publish("step", step)

    def delta(self, text: str) -> None:
        if text:
            self._text.append(text)
            self._publish("message_delta", {"text": text})

    def draft(self, payload: dict[str, Any]) -> None:
        self.drafts.append(payload)
        self._publish("draft", payload)

    def message_completed(self, message_id: UUID, text: str, evidence: list[dict[str, Any]]) -> None:
        self._publish("message_completed", {"message_id": str(message_id), "text": text, "evidence": evidence})

    def error(self, code: str, message: str) -> None:
        self._publish("error", {"code": code, "message": message})

    def finished(self, status: str, partial_reason: str | None) -> None:
        self._publish("run_finished", {"status": status, "partial_reason": partial_reason})

    @property
    def streamed_text(self) -> str:
        return "".join(self._text)

    def stored_events(self) -> list[dict[str, Any]]:
        return [dict(e) for e in self._events]
