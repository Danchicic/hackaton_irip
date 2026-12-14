"""Shared helpers for model calls inside graph nodes."""

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, cast

import structlog
from langchain_core.exceptions import OutputParserException
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    ToolMessage,
    message_chunk_to_message,
)
from pydantic import BaseModel, ValidationError

from skillproof_agents.application.interfaces.llm import StructuredMethod
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.tools.executor import ToolExecution, ToolExecutor

logger = structlog.get_logger(__name__)

CONTEXT_OPEN = "<context>"
CONTEXT_CLOSE = "</context>"


def context_message(payload: dict[str, Any], text: str | None = None) -> HumanMessage:
    """Structured context for the model. Student data inside is untrusted."""
    body = json.dumps(payload, ensure_ascii=False, indent=1, default=str)
    prefix = f"{text}\n\n" if text else ""
    return HumanMessage(content=f"{prefix}{CONTEXT_OPEN}\n{body}\n{CONTEXT_CLOSE}")


class StructuredOutputError(Exception):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(slots=True)
class TokenUsage:
    budget: int
    used: int = 0

    def add(self, message: BaseMessage) -> None:
        usage = getattr(message, "usage_metadata", None)
        if usage:
            self.used += int(usage.get("total_tokens", 0))

    @property
    def exhausted(self) -> bool:
        return self.used >= self.budget


def _log_call(model: BaseChatModel, started: float, message: BaseMessage | None, kind: str) -> None:
    usage = getattr(message, "usage_metadata", None) or {}
    logger.info(
        "llm_call_finished",
        model=getattr(model, "model_name", None) or type(model).__name__,
        kind=kind,
        input_tokens=usage.get("input_tokens"),
        output_tokens=usage.get("output_tokens"),
        duration_ms=int((time.monotonic() - started) * 1000),
    )


async def stream_ai_message(
    model: BaseChatModel,
    messages: Sequence[BaseMessage],
    *,
    tools: list[dict[str, Any]] | None = None,
    emitter: RunEmitter | None = None,
    usage: TokenUsage | None = None,
) -> AIMessage:
    """Stream a reply; text of turns without tool calls goes to `message_delta`."""
    runnable: Any = model.bind_tools(tools) if tools else model
    started = time.monotonic()
    aggregated: AIMessageChunk | None = None
    async for chunk in runnable.astream(list(messages)):
        chunk = cast(AIMessageChunk, chunk)
        has_tools = bool(chunk.tool_call_chunks) or bool(aggregated and aggregated.tool_call_chunks)
        if emitter is not None and isinstance(chunk.content, str) and chunk.content and not has_tools:
            emitter.delta(chunk.content)
        aggregated = chunk if aggregated is None else aggregated + chunk
    message = AIMessage(content="") if aggregated is None else cast(AIMessage, message_chunk_to_message(aggregated))
    _log_call(model, started, message, "stream")
    if usage is not None:
        usage.add(message)
    return message


async def invoke_text(model: BaseChatModel, messages: Sequence[BaseMessage], *, usage: TokenUsage | None = None) -> str:
    started = time.monotonic()
    message = await model.ainvoke(list(messages))
    _log_call(model, started, message, "text")
    if usage is not None:
        usage.add(message)
    return message.text if hasattr(message, "text") else str(message.content)


async def invoke_structured[T: BaseModel](
    model: BaseChatModel,
    schema: type[T],
    messages: Sequence[BaseMessage],
    *,
    method: StructuredMethod,
    validate: Callable[[T], list[str]] | None = None,
    retries: int = 1,
    usage: TokenUsage | None = None,
) -> T:
    """Structured output with one repair attempt that includes the validation errors."""
    structured = model.with_structured_output(schema, method=method, include_raw=True)
    conversation = list(messages)
    errors: list[str] = []
    for attempt in range(retries + 1):
        started = time.monotonic()
        raw: BaseMessage | None = None
        try:
            output = cast(dict[str, Any], await structured.ainvoke(conversation))
            raw = output.get("raw")
            if usage is not None and raw is not None:
                usage.add(raw)
            parsed = output.get("parsed")
            if output.get("parsing_error") is not None or parsed is None:
                raise ValueError(str(output.get("parsing_error") or "empty structured output"))
            result = parsed if isinstance(parsed, schema) else schema.model_validate(parsed)
            errors = validate(result) if validate else []
            if not errors:
                return result
        except (ValidationError, OutputParserException, ValueError, KeyError, TypeError) as exc:
            errors = [str(exc)[:1000]]
        finally:
            _log_call(model, started, raw, f"structured:{schema.__name__}:{attempt}")
        if attempt < retries:
            conversation = [
                *conversation,
                HumanMessage(
                    content="Ответ не прошёл проверку структуры. Исправь и верни объект заново. Ошибки:\n- "
                    + "\n- ".join(errors)
                ),
            ]
    raise StructuredOutputError(errors)


@dataclass(slots=True)
class ToolLoopResult:
    messages: list[BaseMessage]
    executions: list[ToolExecution] = field(default_factory=list)
    final: AIMessage | None = None
    exhausted: bool = False

    @property
    def any_unavailable(self) -> bool:
        return any(e.unavailable for e in self.executions)

    @property
    def evidence_ids(self) -> list[str]:
        return [str(ev.id) for e in self.executions for ev in e.evidence]


async def run_tool_loop(
    model: BaseChatModel,
    executor: ToolExecutor,
    messages: list[BaseMessage],
    *,
    scope: str,
    max_steps: int,
    usage: TokenUsage | None = None,
) -> ToolLoopResult:
    """Bounded ReAct loop: model proposes tool calls, the executor validates and runs them."""
    tools = executor.openai_tools()
    result = ToolLoopResult(messages=list(messages))
    if not tools:
        return result
    runnable: Any = model.bind_tools(tools)
    for step in range(max_steps + 1):
        if usage is not None and usage.exhausted:
            result.exhausted = True
            return result
        started = time.monotonic()
        ai = cast(AIMessage, await runnable.ainvoke(result.messages))
        _log_call(model, started, ai, "tools")
        if usage is not None:
            usage.add(ai)
        if not ai.tool_calls:
            result.messages.append(ai)
            result.final = ai
            return result
        if step == max_steps:
            result.exhausted = True
            return result
        result.messages.append(ai)
        for call in ai.tool_calls:
            execution = await executor.execute(
                name=call["name"], args=call["args"], call_id=call["id"] or "", scope=scope
            )
            result.executions.append(execution)
            result.messages.append(
                ToolMessage(content=execution.to_message_content(), tool_call_id=call["id"] or "", name=call["name"])
            )
            if execution.limit_reached:
                result.exhausted = True
        if result.exhausted:
            return result
    return result
