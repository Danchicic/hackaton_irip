"""An app that gives no HTTP answer is a launch problem (`not_checked`), not a violation by the student."""

from typing import Any
from uuid import uuid4

from skillproof_agents.application.interfaces.sandbox import HttpResult
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.tools.base import ToolContext, ToolSettings
from skillproof_agents.application.tools.executor import ToolBudget, ToolExecutor
from skillproof_agents.application.tools.registry import submission_toolset
from skillproof_agents.infrastructure.sandbox.fake import FakeSandboxClient
from tests.fakes.journal import InMemoryToolJournal


class UnreachableSandbox(FakeSandboxClient):
    async def http_request(self, **kwargs: Any) -> HttpResult:  # type: ignore[override]
        return HttpResult(status=0, headers={}, body="", elapsed_ms=3)


def executor(sandbox: FakeSandboxClient, fmt: str = "archive") -> ToolExecutor:
    ctx = ToolContext(run_id=uuid4(), settings=ToolSettings(), sandbox=sandbox)
    return ToolExecutor(
        ctx=ctx,
        journal=InMemoryToolJournal(),
        tools=submission_toolset(fmt, agent="review"),  # type: ignore[arg-type]
        emitter=RunEmitter(ctx.run_id),
        budget=ToolBudget(10),
        node="test",
    )


async def test_no_http_answer_is_tool_unavailable_without_evidence() -> None:
    result = await executor(UnreachableSandbox()).execute(
        name="app_http_request", args={"method": "GET", "path": "/users"}, call_id="c1", scope="req:1"
    )
    assert not result.ok
    assert result.unavailable
    assert not result.evidence
    assert "сбой запуска" in (result.error or "")


async def test_archive_submissions_get_code_tools() -> None:
    names = {t.name for t in submission_toolset("archive", agent="review")}
    assert {"app_http_request", "app_logs", "repo_read_file"} <= names
    assert "doc_read" not in names
