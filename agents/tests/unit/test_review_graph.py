"""ReviewAgent scenarios from docs/agents/review-agent.md on the fake model and fake sandbox."""

import json
from typing import Any

from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from skillproof_agents.application.graphs.review.graph import ReviewDeps, build_review_graph
from skillproof_agents.infrastructure.llm.fake.common import extract_context
from skillproof_agents.infrastructure.llm.fake.model import FakeChatModel
from skillproof_agents.infrastructure.sandbox.fake import FAKE_HASH, FakeSandboxClient
from tests.fakes.documents import fixture_ref
from tests.fakes.graphs import base_deps, config

REQUIREMENTS = [
    {"id": "r1", "text": "Возвращать 201 при регистрации"},
    {"id": "r2", "text": "Возвращать 409 при повторной регистрации"},
    {"id": "r3", "text": "Возвращать 401 при запросе списка пользователей без авторизации"},
    {"id": "r4", "text": "Не возвращать хеш пароля в ответах API"},
]


async def run_review(request: dict[str, Any], sandbox: FakeSandboxClient | None) -> tuple[dict[str, Any], ReviewDeps]:
    deps = ReviewDeps(**base_deps("review"), sandbox=sandbox)
    graph = build_review_graph(deps, InMemorySaver())
    state = await graph.ainvoke({"request": request}, config(str(deps.run_id)))
    return state, deps


def github_request() -> dict[str, Any]:
    return {"submission_format": "github", "requirements": REQUIREMENTS, "scenarios": [], "document": None}


async def test_statuses_pass_but_hash_leak_is_reported_with_handler_and_hidden_value() -> None:
    state, deps = await run_review(github_request(), FakeSandboxClient())
    teacher = state["result"]["teacher"]
    by_id = {r["requirement_id"]: r for r in teacher["requirements"]}
    assert [by_id[r]["status"] for r in ("r1", "r2", "r3")] == ["passed", "passed", "passed"]
    assert by_id["r4"]["status"] == "failed"
    assert "password_hash" in by_id["r4"]["explanation"] and "app/main.py" in by_id["r4"]["explanation"]
    cited = {e["id"]: e for e in teacher["evidence"] if e["id"] in by_id["r4"]["evidence_ids"]}
    assert {e["kind"] for e in cited.values()} == {"http", "file"}
    assert FAKE_HASH not in json.dumps(state["result"], ensure_ascii=False)
    assert teacher["requirements_passed"] == 3 and state["status"] == "completed"
    assert all(q["reference_answer"] for q in teacher["individual_questions"])
    assert [f["requirement_id"] for f in state["result"]["student"]["feedback"]] == ["r4"]
    # Every cited evidence id was issued by a tool in this run.
    issued = {str(e.id) for e in deps.journal.evidence}  # type: ignore[attr-defined]
    assert all(eid in issued for r in teacher["requirements"] for eid in r["evidence_ids"])


async def test_unavailable_sandbox_leaves_requirements_not_checked_and_run_partial() -> None:
    state, _ = await run_review(github_request(), FakeSandboxClient(unavailable="503 sandbox.not_ready"))
    teacher = state["result"]["teacher"]
    assert {r["status"] for r in teacher["requirements"]} == {"not_checked"}
    assert state["status"] == "partial" and "сбоя инструментов" in teacher["partial_reason"]
    assert state["result"]["student"]["feedback"] == []


async def test_document_review_cites_pages_and_never_calls_vm() -> None:
    sandbox = FakeSandboxClient()
    request = {
        "submission_format": "file",
        "document": fixture_ref("otchet_lab3.pdf").model_dump(),
        "requirements": [
            {"id": "d1", "text": "Описана архитектура приложения"},
            {"id": "d2", "text": "Возвращать 201 при регистрации"},
        ],
        "scenarios": [],
    }
    state, _ = await run_review(request, sandbox)
    teacher = state["result"]["teacher"]
    by_id = {r["requirement_id"]: r for r in teacher["requirements"]}
    assert by_id["d1"]["status"] == "passed"
    assert "стр. 2" in by_id["d1"]["explanation"]
    # The author's claim about running the app does not confirm the run.
    assert by_id["d2"]["status"] == "not_checked"
    assert sandbox.calls == []
    assert all(e["kind"] == "page" for e in teacher["evidence"])


class JsonSummaryModel(FakeChatModel):
    """Real models sometimes echo the JSON context instead of writing the summary."""

    async def _agenerate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        if extract_context(messages).get("task") == "teacher_summary":
            reply = json.dumps({"criteria": [{"id": "r1", "status": "passed"}], "individual_questions": []})
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=reply))])
        return await super()._agenerate(messages, stop, run_manager, **kwargs)


async def test_json_reply_is_not_stored_as_teacher_summary() -> None:
    deps = ReviewDeps(**base_deps("review", model=JsonSummaryModel()), sandbox=FakeSandboxClient())
    state = await build_review_graph(deps, InMemorySaver()).ainvoke(
        {"request": github_request()}, config(str(deps.run_id))
    )
    summary = state["result"]["teacher"]["summary"]
    assert summary == "Выполнено 3 из 4 требований."
    assert state["summary"] == summary
