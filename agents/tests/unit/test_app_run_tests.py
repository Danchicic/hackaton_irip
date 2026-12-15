"""app_run_tests runs inside the student's compose service; a runner that cannot start is no verdict."""

from typing import Any
from uuid import uuid4

from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.tools.base import ToolContext, ToolSettings
from skillproof_agents.application.tools.executor import ToolBudget, ToolExecution, ToolExecutor
from skillproof_agents.application.tools.registry import submission_toolset
from skillproof_agents.infrastructure.sandbox.fake import FakeSandboxClient
from tests.fakes.journal import InMemoryToolJournal
from tests.unit.test_review_graph import run_review

OCI_ERROR = (
    "OCI runtime exec failed: exec failed: unable to start container process: "
    'exec: "python": executable file not found in $PATH: unknown\n'
)


async def run_tests(sandbox: FakeSandboxClient, **args: Any) -> ToolExecution:
    ctx = ToolContext(run_id=uuid4(), settings=ToolSettings(), sandbox=sandbox)
    executor = ToolExecutor(
        ctx=ctx,
        journal=InMemoryToolJournal(),
        tools=submission_toolset("github", agent="review"),
        emitter=RunEmitter(ctx.run_id),
        budget=ToolBudget(10),
        node="test",
    )
    return await executor.execute(name="app_run_tests", args=args, call_id="t", scope="survey")


async def test_tests_run_inside_service_built_from_repo_root() -> None:
    sandbox = FakeSandboxClient(compose_services={"db": None, "worker": "worker", "api": "."})
    result = await run_tests(sandbox)
    assert result.ok, result.error
    assert result.result["service"] == "api"
    assert sandbox.commands[-1][:6] == ["docker", "compose", "exec", "-T", "api", "python"]
    assert result.result["passed"] is True and result.result["coverage"] == 87


async def test_explicit_service_is_used_and_must_be_running() -> None:
    sandbox = FakeSandboxClient(compose_services={"api": ".", "tests": "."})
    assert (await run_tests(sandbox, service="tests")).result["service"] == "tests"
    missing = await run_tests(sandbox, service="web")
    assert not missing.ok and not missing.unavailable
    assert "web не запущен" in str(missing.error)


async def test_missing_runner_is_unavailable_not_a_failed_test_run() -> None:
    sandbox = FakeSandboxClient(tests_output=OCI_ERROR, tests_exit_code=126)
    result = await run_tests(sandbox)
    assert not result.ok and result.unavailable
    assert "executable file not found" in str(result.error)


async def test_no_service_built_from_repo_is_unavailable() -> None:
    result = await run_tests(FakeSandboxClient(compose_services={"db": None, "cache": None}))
    assert not result.ok and result.unavailable
    assert "Не найден запущенный сервис" in str(result.error)


async def test_review_marks_tests_requirement_not_checked_when_runner_is_missing() -> None:
    request = {
        "submission_format": "github",
        "requirements": [{"id": "t1", "text": "Тесты проходят"}],
        "scenarios": [],
        "document": None,
    }
    state, _ = await run_review(request, FakeSandboxClient(tests_output=OCI_ERROR, tests_exit_code=126))
    teacher = state["result"]["teacher"]
    assert teacher["requirements"][0]["status"] == "not_checked"
    assert "Тесты: OCI" not in teacher["summary"]
    assert "Тесты не запущены" in teacher["summary"]
