"""`skillproof-agents check-provider`: verify the real model setup before the stand is declared ready.

Checks, each with a short safe message (no keys, no prompts in the output):
- the service is configured for the real provider (no silent fallback to the fake model);
- a chat completion with a forced tool call returns a parsable tool call;
- structured output with the configured method returns a schema-valid object;
- the embedding model returns vectors of the configured dimension (the Qdrant collection is keyed by it);
- a request of working size (about 6000 input tokens, like a review step) is accepted: a nearly empty balance
  passes tiny probes but answers 402 to real work, and the stand must not be declared ready then.

Exit code 0 only when every check passed. Apart from the working-size probe the prompts are tiny.
"""

import asyncio
import json
import sys
from dataclasses import dataclass

from langchain_core.messages import HumanMessage
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from skillproof_agents.config import Settings, get_settings
from skillproof_agents.infrastructure.llm.factory import OpenAIChatModelFactory, OpenAIEmbeddingModel


@dataclass(slots=True)
class CheckResult:
    name: str
    ok: bool
    detail: str


class _Verdict(BaseModel):
    status: str = Field(description="Always the word 'ok'")
    number: int = Field(description="The number 42")


@tool
def report_status(status: str) -> str:
    """Report the status word given by the user."""
    return status


def _safe_error(exc: BaseException) -> str:
    """Exception class and HTTP status only: provider messages may echo request data."""
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    return f"{type(exc).__name__}" + (f" (HTTP {status})" if status else "")


async def _run(settings: Settings) -> list[CheckResult]:
    results: list[CheckResult] = []
    configured = settings.llm_provider == "openai" and settings.openai_api_key is not None
    results.append(
        CheckResult(
            "config",
            configured,
            f"provider={settings.llm_provider} model={settings.llm_model} "
            f"structured={settings.llm_structured_method} sandbox_client={settings.sandbox_client}"
            if configured
            else "LLM_PROVIDER must be 'openai' and OPENAI_API_KEY must be set",
        )
    )
    if not configured:
        return results
    factory = OpenAIChatModelFactory(settings)

    try:
        model = factory.create().bind_tools([report_status], tool_choice="report_status")
        reply = await model.ainvoke([HumanMessage("Call report_status with status 'ok'.")])
        calls = getattr(reply, "tool_calls", []) or []
        ok = bool(calls) and calls[0].get("name") == "report_status"
        results.append(CheckResult("tool_call", ok, "tool call returned" if ok else "no tool call in the reply"))
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        results.append(CheckResult("tool_call", False, _safe_error(exc)))

    try:
        structured = factory.create().with_structured_output(_Verdict, method=factory.structured_method)
        verdict = await structured.ainvoke([HumanMessage("Return status 'ok' and number 42.")])
        ok = isinstance(verdict, _Verdict)
        results.append(CheckResult("structured_output", ok, "schema-valid object" if ok else "invalid object"))
    except Exception as exc:  # noqa: BLE001
        results.append(CheckResult("structured_output", False, _safe_error(exc)))

    try:
        # Synthetic filler of working size; the provider reserves the cost of the request before answering.
        filler = " ".join(f"строка {i}: синтетический текст для проверки размера запроса." for i in range(700))
        structured = factory.create().with_structured_output(_Verdict, method=factory.structured_method)
        verdict = await structured.ainvoke([HumanMessage(f"{filler}\n\nReturn status 'ok' and number 42.")])
        ok = isinstance(verdict, _Verdict)
        results.append(CheckResult("working_size", ok, "request of working size accepted" if ok else "invalid object"))
    except Exception as exc:  # noqa: BLE001
        detail = _safe_error(exc)
        if "402" in detail:
            detail += ": balance does not cover a working request"
        results.append(CheckResult("working_size", False, detail))

    try:
        vector = await OpenAIEmbeddingModel(settings).embed_query("проверка")
        ok = len(vector) == settings.embedding_dimensions
        detail = f"dimension {len(vector)}" + ("" if ok else f", expected {settings.embedding_dimensions}")
        results.append(CheckResult("embeddings", ok, f"{settings.embedding_model}: {detail}"))
    except Exception as exc:  # noqa: BLE001
        results.append(CheckResult("embeddings", False, _safe_error(exc)))
    return results


def main(as_json: bool = False) -> int:
    results = asyncio.run(_run(get_settings()))
    passed = all(r.ok for r in results)
    if as_json:
        print(json.dumps({"ok": passed, "checks": [r.__dict__ for r in results]}, ensure_ascii=False))  # noqa: T201
    else:
        for r in results:
            print(f"{'OK  ' if r.ok else 'FAIL'} {r.name}: {r.detail}")  # noqa: T201 - CLI output
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main(as_json="--json" in sys.argv))
