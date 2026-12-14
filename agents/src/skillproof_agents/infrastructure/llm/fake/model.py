"""Deterministic chat model for development and tests without network access.

It implements `bind_tools`, so LangChain's default `with_structured_output` works through a
forced tool call, exactly like a function-calling provider.
"""

import re
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from typing import Any

from langchain_core.callbacks import AsyncCallbackManagerForLLMRun, CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.messages.tool import tool_call_chunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import ConfigDict, Field

from skillproof_agents.infrastructure.llm.fake.brain import FakeBrain


def _usage(messages: list[BaseMessage], reply: AIMessage) -> dict[str, int]:
    prompt = sum(len(str(m.content)) for m in messages) // 4
    completion = (len(str(reply.content)) + len(str(reply.tool_calls))) // 4
    return {"input_tokens": prompt, "output_tokens": completion, "total_tokens": prompt + completion}


class FakeChatModel(BaseChatModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    brain: FakeBrain = Field(default_factory=FakeBrain)
    words_per_chunk: int = 3

    @property
    def _llm_type(self) -> str:
        return "skillproof-fake"

    @property
    def model_name(self) -> str:
        return "skillproof-fake"

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        formatted = [convert_to_openai_tool(t) for t in tools]
        return self.bind(tools=formatted, tool_choice=tool_choice, **kwargs)

    def _decide(self, messages: list[BaseMessage], kwargs: dict[str, Any]) -> AIMessage:
        tools = kwargs.get("tools") or []
        names = [t["function"]["name"] for t in tools]
        reply = self.brain.respond(messages, names, kwargs.get("tool_choice"))
        reply.usage_metadata = _usage(messages, reply)  # type: ignore[assignment]
        return reply

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._decide(messages, kwargs))])

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return self._generate(messages, stop, **kwargs)

    def _chunks(self, reply: AIMessage) -> Iterator[ChatGenerationChunk]:
        if reply.tool_calls:
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="",
                    tool_call_chunks=[
                        tool_call_chunk(name=c["name"], args=_json(c["args"]), id=c["id"], index=i)
                        for i, c in enumerate(reply.tool_calls)
                    ],
                    usage_metadata=reply.usage_metadata,
                )
            )
            return
        words = re.findall(r"\S+\s*", str(reply.content))
        for i in range(0, len(words), self.words_per_chunk):
            last = i + self.words_per_chunk >= len(words)
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content="".join(words[i : i + self.words_per_chunk]),
                    usage_metadata=reply.usage_metadata if last else None,
                )
            )

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        yield from self._chunks(self._decide(messages, kwargs))

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        for chunk in self._chunks(self._decide(messages, kwargs)):
            yield chunk


def _json(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)
