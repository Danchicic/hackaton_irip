"""File write/delete in the sandbox gateway, on a local directory that stands in for the sandbox."""

import asyncio
import time
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from skillproof.application.interfaces.sandbox import (
    ExecResult,
    OutputCallback,
    Sandbox,
    SandboxProvider,
    SandboxRef,
    SandboxSpec,
)
from skillproof.application.pipeline.gateway import SandboxGatewayService
from skillproof.domain.common.errors import PayloadTooLargeError, ValidationError
from skillproof.domain.submissions.entities import SandboxProviderKind


class LocalDirSandbox(Sandbox):
    async def exec(
        self,
        cmd: Sequence[str],
        *,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout_s: float,
        on_output: OutputCallback | None = None,
        max_output_bytes: int = 256 * 1024,
    ) -> ExecResult:
        started = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        out, err = await asyncio.wait_for(proc.communicate(), timeout_s)
        return ExecResult(
            exit_code=proc.returncode or 0,
            stdout=out.decode(),
            stderr=err.decode(),
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    async def put_file(self, path: str, data: bytes) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(data)  # noqa: ASYNC240

    async def get_file(self, path: str, *, max_bytes: int) -> bytes:
        try:
            return Path(path).read_bytes()[:max_bytes]  # noqa: ASYNC240
        except OSError as exc:
            raise FileNotFoundError(path) from exc

    async def close(self) -> None:
        return None


class LocalDirProvider(SandboxProvider):
    kind = SandboxProviderKind.LOCAL_DOCKER

    async def create(self, spec: SandboxSpec) -> SandboxRef:
        raise NotImplementedError

    async def connect(self, ref: SandboxRef) -> Sandbox:
        return LocalDirSandbox()

    async def destroy(self, ref: SandboxRef) -> None:
        return None

    async def is_alive(self, ref: SandboxRef) -> bool:
        return True


class AuthorizedGateway(SandboxGatewayService):
    """Skips token and database checks: they are covered by the API tests."""

    def __init__(self, workdir: Path) -> None:
        self._provider = LocalDirProvider()
        self._ref = SandboxRef(SandboxProviderKind.LOCAL_DOCKER, "local", str(workdir))

    async def authorize(self, token: str | None, sandbox_id: uuid.UUID) -> tuple[Any, SandboxRef]:
        return SimpleNamespace(id=sandbox_id), self._ref


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / ".git").mkdir(parents=True)
    (root / "app").mkdir()
    (root / "app" / "main.py").write_text("print('student')\n")
    return root


SID = uuid.uuid4()


async def test_write_creates_and_overwrites_files(workdir: Path) -> None:
    gateway = AuthorizedGateway(workdir)
    created = await gateway.write_file("t", SID, "checks/probe.py", "print(1)\n", "run")
    assert created.created
    assert (workdir / "checks" / "probe.py").read_text() == "print(1)\n"
    updated = await gateway.write_file("t", SID, "app/main.py", "print(2)\n", "run")
    assert not updated.created
    assert (workdir / "app" / "main.py").read_text() == "print(2)\n"


@pytest.mark.parametrize("path", ["../escape.py", ".", ".git/config", "app/../.git/hooks/pre-commit"])
async def test_write_rejects_paths_outside_editable_area(workdir: Path, path: str) -> None:
    with pytest.raises(ValidationError):
        await AuthorizedGateway(workdir).write_file("t", SID, path, "x", "run")


async def test_write_rejects_directory_and_oversized_content(workdir: Path) -> None:
    gateway = AuthorizedGateway(workdir)
    with pytest.raises(ValidationError, match="каталог"):
        await gateway.write_file("t", SID, "app", "x", "run")
    with pytest.raises(PayloadTooLargeError):
        await gateway.write_file("t", SID, "big.txt", "x" * (256 * 1024 + 1), "run")


async def test_delete_file_and_directory(workdir: Path) -> None:
    gateway = AuthorizedGateway(workdir)
    assert (await gateway.delete_path("t", SID, "app/main.py", False, "run")).type == "file"
    assert not (workdir / "app" / "main.py").exists()
    (workdir / "tmp" / "nested").mkdir(parents=True)
    (workdir / "tmp" / "nested" / "a.txt").write_text("a")
    with pytest.raises(ValidationError):
        await gateway.delete_path("t", SID, "tmp", False, "run")
    assert (await gateway.delete_path("t", SID, "tmp", True, "run")).type == "dir"
    assert not (workdir / "tmp").exists()


async def test_delete_missing_and_protected_paths(workdir: Path) -> None:
    gateway = AuthorizedGateway(workdir)
    with pytest.raises(ValidationError, match="не найден"):
        await gateway.delete_path("t", SID, "nope.txt", False, "run")
    with pytest.raises(ValidationError):
        await gateway.delete_path("t", SID, ".git", True, "run")
    with pytest.raises(ValidationError):
        await gateway.delete_path("t", SID, ".", True, "run")
    assert (workdir / ".git").is_dir()


async def test_read_missing_file_is_a_request_error(workdir: Path) -> None:
    with pytest.raises(ValidationError, match="не найден"):
        await AuthorizedGateway(workdir).read_file("t", SID, "nope.txt", 100, "run")
