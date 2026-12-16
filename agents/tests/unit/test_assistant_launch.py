"""Story 4: the assistant itself launches the selected attempt's version (`app_deploy`) and then proves
"same version, same e-mail → 201, then 409" with the request bodies, the log and the handler code."""

from typing import Any
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver

from skillproof_agents.application.graphs.assistant.graph import AssistantDeps, build_assistant_graph
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.tools.base import ToolContext, ToolSettings
from skillproof_agents.application.tools.executor import ToolBudget, ToolExecutor
from skillproof_agents.application.tools.masking import email_fingerprint
from skillproof_agents.application.tools.registry import submission_toolset
from skillproof_agents.infrastructure.sandbox.fake import FakeSandboxClient, SyntheticApp
from tests.fakes.graphs import base_deps, config
from tests.fakes.journal import InMemoryToolJournal

EMAIL = "e2e-story4-0001@example.com"
REQUEST = (
    "Запусти выбранную работу на сервере. Создай пользователя с указанным тестовым email, затем повтори "
    "регистрацию с тем же email. Покажи ответы приложения, журнал выполнения и участок кода, который "
    f"обрабатывает регистрацию.\nТестовый email: {EMAIL}"
)
REQUIREMENTS = [
    {"id": "r1", "text": "POST /register с новым email возвращает HTTP 201"},
    {"id": "r2", "text": "Повторная регистрация с тем же email возвращает HTTP 409"},
]


async def ask(
    text: str, sandbox: FakeSandboxClient, journal: InMemoryToolJournal, status: str | None
) -> tuple[dict[str, Any], AssistantDeps]:
    deps = AssistantDeps(**base_deps("assistant", journal=journal), sandbox=sandbox)

    async def known() -> set[str]:
        return {str(e.id) for e in journal.evidence}

    deps.known_evidence_ids = known
    graph = build_assistant_graph(deps, InMemorySaver())
    request = {
        "text": text,
        "submission_format": "archive",
        "document": None,
        "sandbox_status": status,
        "requirements": REQUIREMENTS,
    }
    return await graph.ainvoke({"request": request}, config(f"chat-{uuid4()}")), deps


async def test_agent_launches_stopped_attempt_then_registers_twice_with_one_email() -> None:
    journal = InMemoryToolJournal()
    sandbox = FakeSandboxClient(app=SyntheticApp(leak_hash=False), stopped=True)
    state, _ = await ask(REQUEST, sandbox, journal, "stopped")

    # The launch is the agent's own tool call and comes before any other access to the environment.
    assert sandbox.deploys == 1
    assert sandbox.calls[0] == "deploy"
    tools = [c.tool for c in sorted(journal.calls.values(), key=lambda c: c.started_at)]
    assert tools[0] == "app_deploy"
    assert tools.count("app_http_request") == 2

    http = [e for e in journal.evidence if e.kind.value == "http"]
    assert [e.ref for e in http] == ["POST /register → 201", "POST /register → 409"]
    # Both requests carried the same e-mail: the fingerprint of the address the teacher gave.
    fingerprint = email_fingerprint(EMAIL)
    assert all("запрос: " in e.excerpt and fingerprint in e.excerpt for e in http)
    assert EMAIL not in "".join(e.excerpt for e in journal.evidence)
    assert "Synthetic-Passw0rd!" not in "".join(e.excerpt for e in journal.evidence)
    refs = [e.ref for e in journal.evidence]
    assert any(r.startswith("запуск попытки 1") for r in refs)
    assert any(e.kind.value == "log" and "журнал" in e.ref for e in journal.evidence)

    reply = state["reply"]
    assert "Запустил выбранную работу" in reply and "archive sha256" in reply
    assert "→ 201" in reply and "→ 409" in reply
    assert "«Повторная регистрация с тем же email возвращает HTTP 409»" in reply
    assert "app/main.py" in reply


async def test_running_environment_is_not_relaunched_without_request() -> None:
    journal = InMemoryToolJournal()
    sandbox = FakeSandboxClient(app=SyntheticApp(leak_hash=False))
    await ask("Дважды зарегистрируй пользователя с одним тестовым email", sandbox, journal, "running")
    assert sandbox.deploys == 0


async def test_failed_launch_is_reported_with_build_log_and_nothing_else_runs() -> None:
    journal = InMemoryToolJournal()
    sandbox = FakeSandboxClient(stopped=True, deploy_fails=True)
    state, _ = await ask(REQUEST, sandbox, journal, "stopped")
    assert sandbox.calls == ["deploy"]
    assert "не удался" in state["reply"] and "docker compose build" in state["reply"]


def chat_executor(sandbox: FakeSandboxClient, agent: str = "assistant") -> ToolExecutor:
    ctx = ToolContext(run_id=uuid4(), settings=ToolSettings(), sandbox=sandbox)
    return ToolExecutor(
        ctx=ctx,
        journal=InMemoryToolJournal(),
        tools=submission_toolset("archive", agent=agent),  # type: ignore[arg-type]
        emitter=RunEmitter(ctx.run_id),
        budget=ToolBudget(10),
        node="tools",
    )


async def test_stopped_environment_answers_410_with_a_hint_to_launch() -> None:
    result = await chat_executor(FakeSandboxClient(stopped=True)).execute(
        name="repo_list_files", args={}, call_id="c1", scope="chat"
    )
    assert result.unavailable and "app_deploy" in (result.error or "")


def test_only_the_chat_can_launch_the_work() -> None:
    assert "app_deploy" in {t.name for t in submission_toolset("archive", agent="assistant")}
    assert "app_deploy" not in {t.name for t in submission_toolset("archive", agent="review")}
    assert "app_deploy" not in {t.name for t in submission_toolset("file", agent="assistant")}
