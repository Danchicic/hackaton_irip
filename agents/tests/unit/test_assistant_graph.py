"""AssistantAgent scenarios from docs/agents/assistant-agent.md."""

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from skillproof_agents.application.graphs.assistant.graph import AssistantDeps, build_assistant_graph
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.infrastructure.sandbox.fake import FakeSandboxClient
from tests.fakes.documents import fixture_ref
from tests.fakes.graphs import base_deps, config
from tests.fakes.journal import InMemoryToolJournal


async def ask(
    text: str,
    *,
    sandbox: FakeSandboxClient | None,
    journal: InMemoryToolJournal,
    saver: InMemorySaver,
    fmt: str = "github",
    document: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], AssistantDeps]:
    deps = AssistantDeps(**base_deps("assistant", journal=journal), sandbox=sandbox)

    async def known() -> set[str]:
        return {str(e.id) for e in journal.evidence}

    deps.known_evidence_ids = known
    graph = build_assistant_graph(deps, saver)
    request = {"text": text, "submission_format": fmt, "document": document, "requirements": []}
    state = await graph.ainvoke({"request": request}, config("chat-1"))
    return state, deps


async def test_double_registration_then_scenario_draft() -> None:
    journal, saver, sandbox = InMemoryToolJournal(), InMemorySaver(), FakeSandboxClient()
    state, deps = await ask(
        "Дважды зарегистрируй пользователя с одним тестовым email", sandbox=sandbox, journal=journal, saver=saver
    )
    assert "→ 201" in state["reply"] and "→ 409" in state["reply"]
    assert "app/main.py" in state["reply"] and "Журнал" in state["reply"]
    assert {e.kind.value for e in journal.evidence} >= {"http", "log", "file"}
    assert state["draft"] is None

    state, deps = await ask("Сохрани эту проверку как сценарий", sandbox=sandbox, journal=journal, saver=saver)
    draft = state["draft"]
    assert draft["kind"] == "scenario" and "409" in draft["expected"]
    http_ids = {str(e.id) for e in journal.evidence if e.kind.value == "http"}
    assert set(draft["evidence_ids"]) <= http_ids
    assert isinstance(deps.emitter, RunEmitter) and deps.emitter.drafts == [draft]


async def test_pdf_chat_finds_architecture_and_refuses_to_run_tests() -> None:
    journal, saver = InMemoryToolJournal(), InMemorySaver()
    document = fixture_ref("otchet_lab3.pdf").model_dump()
    state, _ = await ask(
        "Где описана архитектура?", sandbox=None, journal=journal, saver=saver, fmt="file", document=document
    )
    assert "стр. 2" in state["reply"] and "Архитектура" in state["reply"]

    sandbox = FakeSandboxClient()
    state, _ = await ask("Запусти тесты", sandbox=sandbox, journal=journal, saver=saver, fmt="file", document=document)
    assert "недоступен" in state["reply"]
    assert sandbox.calls == []
