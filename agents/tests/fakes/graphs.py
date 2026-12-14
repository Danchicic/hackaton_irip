"""Builders of graph dependencies with the fake model, fake sandbox and in-memory journal."""

from typing import Any
from uuid import UUID, uuid4

from skillproof_agents.application.graphs.common.llm import TokenUsage
from skillproof_agents.application.prompts import load_prompt
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.tools.base import ToolSettings
from skillproof_agents.application.tools.executor import ToolBudget
from skillproof_agents.infrastructure.llm.fake.model import FakeChatModel
from tests.fakes.documents import FixtureLoader
from tests.fakes.journal import InMemoryToolJournal


def base_deps(
    prompt: str,
    *,
    run_id: UUID | None = None,
    journal: InMemoryToolJournal | None = None,
    model: Any = None,
    max_calls: int = 60,
) -> dict[str, Any]:
    run_id = run_id or uuid4()
    return {
        "run_id": run_id,
        "model": model or FakeChatModel(),
        "structured_method": "function_calling",
        "prompt": load_prompt(prompt),
        "journal": journal or InMemoryToolJournal(),
        "emitter": RunEmitter(run_id),
        "tool_settings": ToolSettings(),
        "budget": ToolBudget(max_calls),
        "usage": TokenUsage(1_000_000),
        "max_steps": 8,
        "load_document": FixtureLoader(),
    }


def config(thread: str) -> Any:
    return {"configurable": {"thread_id": thread}, "recursion_limit": 80}
