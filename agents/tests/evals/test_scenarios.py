"""Acceptance scenarios from docs/agents/*-agent.md on a real model (synthetic data, fake sandbox)."""

from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from skillproof_agents.application.graphs.assignment.graph import AssignmentDeps, build_assignment_graph
from skillproof_agents.application.graphs.review.graph import ReviewDeps, build_review_graph
from skillproof_agents.infrastructure.llm.factory import OpenAIChatModelFactory
from skillproof_agents.infrastructure.sandbox.fake import FAKE_HASH, FakeSandboxClient
from tests.fakes.documents import fixture_ref
from tests.fakes.graphs import base_deps, config

pytestmark = pytest.mark.evals


async def test_review_finds_hash_leak(real_model_factory: OpenAIChatModelFactory) -> None:
    deps = ReviewDeps(
        **base_deps("review", model=real_model_factory.create()),
        sandbox=FakeSandboxClient(),
    )
    deps.structured_method = real_model_factory.structured_method
    request = {
        "submission_format": "github",
        "scenarios": [],
        "document": None,
        "requirements": [
            {"id": "r1", "text": "Возвращать 201 при регистрации"},
            {"id": "r2", "text": "Не возвращать хеш пароля в ответах API"},
        ],
    }
    state = await build_review_graph(deps, InMemorySaver()).ainvoke({"request": request}, config("eval-review"))
    statuses = {r["requirement_id"]: r["status"] for r in state["result"]["teacher"]["requirements"]}
    assert statuses["r1"] == "passed"
    assert statuses["r2"] == "failed"
    assert FAKE_HASH not in str(state["result"])


async def test_assignment_extracts_three_codes(real_model_factory: OpenAIChatModelFactory) -> None:
    async def no_memory(*_: Any) -> list[dict[str, Any]]:
        return []

    deps = AssignmentDeps(
        **base_deps("assignment", model=real_model_factory.create()),
        list_memory=no_memory,
        search_memory=no_memory,
    )
    deps.structured_method = real_model_factory.structured_method
    request = {
        "mode": "message",
        "text": "Собери требования по методичке",
        "draft": {},
        "message_ref": "message:m1",
        "use_methodology": True,
        "use_memory": False,
        "submission_format": "github",
        "kind": None,
        "count": None,
        "methodology": fixture_ref("lab3_metodichka.pdf").model_dump(),
    }
    state = await build_assignment_graph(deps, InMemorySaver()).ainvoke(
        {"request": request, "attempts": 0}, config("eval-assignment")
    )
    texts = " ".join(op["text"] for op in state["draft_event"]["requirement_ops"])
    assert all(code in texts for code in ("201", "409", "401"))
