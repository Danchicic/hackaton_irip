"""Sandbox workspace tools: run commands, create, edit and delete files (FakeSandboxClient)."""

from typing import Any
from uuid import uuid4

import pytest

from skillproof_agents.application.interfaces.sandbox import ExecResult
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.tools.base import ToolContext, ToolSettings
from skillproof_agents.application.tools.executor import ToolBudget, ToolExecution, ToolExecutor
from skillproof_agents.application.tools.registry import submission_toolset
from skillproof_agents.domain.tools import EvidenceKind, ToolEffect
from skillproof_agents.infrastructure.sandbox.fake import FakeSandboxClient
from tests.fakes.journal import InMemoryToolJournal

WORKSPACE = {"sandbox_exec", "sandbox_write_file", "sandbox_edit_file", "sandbox_delete"}


class Harness:
    def __init__(self, *, blocked_scopes: set[str] | None = None, sandbox: FakeSandboxClient | None = None) -> None:
        self.sandbox = sandbox or FakeSandboxClient()
        self.journal = InMemoryToolJournal()
        self.ctx = ToolContext(run_id=uuid4(), settings=ToolSettings(), sandbox=self.sandbox)
        self.executor = ToolExecutor(
            ctx=self.ctx,
            journal=self.journal,
            tools=submission_toolset("github", agent="review"),
            emitter=RunEmitter(self.ctx.run_id),
            budget=ToolBudget(50),
            node="test",
            blocked_scopes=blocked_scopes,
        )

    async def call(self, name: str, **args: Any) -> ToolExecution:
        return await self.executor.execute(name=name, args=args, call_id=name, scope="req-1")


def test_workspace_tools_only_for_github_submissions() -> None:
    assert {t.name for t in submission_toolset("github", agent="review")} >= WORKSPACE
    assert {t.name for t in submission_toolset("github", agent="assistant")} >= WORKSPACE
    assert not WORKSPACE & {t.name for t in submission_toolset("file", agent="assistant")}


async def test_write_script_then_run_it() -> None:
    h = Harness()
    written = await h.call("sandbox_write_file", path=".skillproof/check.py", content="print('ok')\n")
    assert written.ok, written.error
    assert written.result == {"path": ".skillproof/check.py", "created": True, "size_bytes": 12, "lines": 1}
    assert h.sandbox.files[".skillproof/check.py"] == "print('ok')\n"

    run = await h.call("sandbox_exec", command="python .skillproof/check.py")
    assert run.ok, run.error
    assert run.result["exit_code"] == 0
    assert "script .skillproof/check.py: ok" in run.result["stdout"]
    assert run.evidence[0].kind is EvidenceKind.TEST
    assert run.evidence[0].ref == "$ python .skillproof/check.py → exit 0"


async def test_exec_reports_failure_exit_code_as_fact() -> None:
    h = Harness()
    run = await h.call("sandbox_exec", command="exit 3")
    assert run.ok
    assert run.result["exit_code"] == 3
    assert run.evidence[0].ref.endswith("exit 3")


async def test_exec_runs_in_requested_directory_and_masks_secrets() -> None:
    captured: dict[str, Any] = {}
    h = Harness()

    async def fake_exec(cmd: list[str], *, cwd: str | None, timeout_s: int) -> ExecResult:
        captured.update(cmd=cmd, cwd=cwd, timeout_s=timeout_s)
        return ExecResult(exit_code=0, stdout="DB_PASSWORD=hunter2\n", stderr="")

    h.sandbox.exec = fake_exec
    run = await h.call("sandbox_exec", command="env | grep PASS", cwd="app", timeout_s=999)
    assert not run.ok  # timeout above the gateway limit is rejected by validation
    run = await h.call("sandbox_exec", command="env | grep PASS", cwd="app", timeout_s=120)
    assert run.ok
    assert captured == {"cmd": ["sh", "-c", "env | grep PASS"], "cwd": "/workspace/app", "timeout_s": 120}
    assert "hunter2" not in run.result["stdout"]
    assert "hunter2" not in run.evidence[0].excerpt


async def test_edit_replaces_exactly_one_fragment() -> None:
    h = Harness()
    before = h.sandbox.files["app/main.py"]
    edited = await h.call(
        "sandbox_edit_file", path="app/main.py", old_text="    return user\n", new_text="    return {}\n"
    )
    assert edited.ok, edited.error
    assert h.sandbox.files["app/main.py"] == before.replace("    return user\n", "    return {}\n")

    missing = await h.call("sandbox_edit_file", path="app/main.py", old_text="no such text", new_text="x")
    assert not missing.ok and "не найден" in (missing.error or "")
    ambiguous = await h.call("sandbox_edit_file", path="app/main.py", old_text="@app.", new_text="@app.")
    assert not ambiguous.ok and "replace_all" in (ambiguous.error or "")
    every = await h.call(
        "sandbox_edit_file", path="app/main.py", old_text="USERS", new_text="ACCOUNTS", replace_all=True
    )
    assert every.ok and every.result["replacements"] > 1
    assert "USERS" not in h.sandbox.files["app/main.py"]


async def test_delete_file_and_directory() -> None:
    h = Harness()
    assert (await h.call("sandbox_delete", path="README.md")).ok
    assert "README.md" not in h.sandbox.files
    not_empty = await h.call("sandbox_delete", path="app")
    assert not not_empty.ok
    deleted = await h.call("sandbox_delete", path="app", recursive=True)
    assert deleted.ok and deleted.result["type"] == "dir"
    assert not any(name.startswith("app/") for name in h.sandbox.files)
    missing = await h.call("sandbox_delete", path="nope.txt")
    assert not missing.ok


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("sandbox_write_file", {"path": "../outside.py", "content": "x"}),
        ("sandbox_write_file", {"path": "/etc/passwd", "content": "x"}),
        ("sandbox_write_file", {"path": ".git/config", "content": "x"}),
        ("sandbox_delete", {"path": ".", "recursive": True}),
        ("sandbox_delete", {"path": ".git", "recursive": True}),
        ("sandbox_edit_file", {"path": "../x", "old_text": "a", "new_text": "b"}),
        ("sandbox_exec", {"command": "ls", "cwd": "../.."}),
    ],
)
async def test_paths_outside_project_are_rejected_before_the_sandbox(tool: str, args: dict[str, Any]) -> None:
    h = Harness()
    result = await h.call(tool, **args)
    assert not result.ok
    assert h.sandbox.calls == []


async def test_agent_changed_files_are_not_student_evidence() -> None:
    h = Harness()
    await h.call("sandbox_edit_file", path="app/main.py", old_text="    return user\n", new_text="    return {}\n")
    read = await h.call("repo_read_file", path="app/main.py")
    assert read.ok
    assert read.result["changed_by_agent"] is True
    assert read.evidence == []
    untouched = await h.call("repo_read_file", path="app/security.py")
    assert "changed_by_agent" not in untouched.result
    assert untouched.evidence

    search = await h.call("repo_search", pattern="hash_password")
    flagged = [m for m in search.result["matches"] if m.get("changed_by_agent")]
    assert flagged and all(m["path"] == "app/main.py" for m in flagged)
    assert all(not e.ref.startswith("app/main.py") for e in search.evidence)

    tests = await h.call("app_run_tests")
    assert tests.result["workspace_changed_by_agent"] is True
    assert tests.result["changed_paths"] == ["app/main.py"]
    assert "изменена агентом" in tests.evidence[0].excerpt


async def test_workspace_tools_are_write_effects_and_not_repeated_after_recovery() -> None:
    h = Harness(blocked_scopes={"req-1"})
    for name, args in [
        ("sandbox_exec", {"command": "ls"}),
        ("sandbox_write_file", {"path": "a.txt", "content": "a"}),
        ("sandbox_edit_file", {"path": "README.md", "old_text": "Lab", "new_text": "Lab"}),
        ("sandbox_delete", {"path": "README.md"}),
    ]:
        result = await h.call(name, **args)
        assert result.unavailable, name
    assert h.sandbox.calls == []
    # Reads in the same scope still work.
    assert (await h.call("repo_read_file", path="README.md")).ok


async def test_long_file_content_is_cut_in_the_journal() -> None:
    h = Harness()
    content = "x = 1\n" * 2000
    assert (await h.call("sandbox_write_file", path=".skillproof/big.py", content=content)).ok
    call = next(iter(h.journal.calls.values()))
    assert call.effect is ToolEffect.WRITE
    assert len(call.args["content"]) < 2200
    assert h.sandbox.files[".skillproof/big.py"] == content


async def test_unavailable_sandbox_is_a_tool_failure() -> None:
    h = Harness(sandbox=FakeSandboxClient(unavailable="503 sandbox.not_ready"))
    result = await h.call("sandbox_exec", command="ls")
    assert not result.ok and result.unavailable


def test_repo_search_command_is_busybox_compatible() -> None:
    from skillproof_agents.application.tools.repo import search_command

    cmd = search_command("def register", "app")
    assert cmd[:2] == ["find", "app"]
    assert not any(part.startswith("--exclude") or part in ("-r", "-rnIE", "-I") for part in cmd)
    assert cmd[cmd.index("-e") + 1] == "def register" and cmd[-3:] == ["--", "{}", "+"]
