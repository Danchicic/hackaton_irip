"""Sandbox abstraction (section 7.1). The same contract serves the pipeline and the agent gateway."""

import shlex
import uuid
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from types import TracebackType
from typing import Self

from skillproof.domain.submissions.entities import SandboxProviderKind


@dataclass(frozen=True, slots=True)
class SandboxSpec:
    attempt_id: uuid.UUID
    sandbox_id: uuid.UUID
    cpus: float
    memory_mb: int
    disk_mb: int
    ttl: timedelta
    labels: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SandboxRef:
    provider: SandboxProviderKind
    external_ref: str
    workdir: str


@dataclass(frozen=True, slots=True)
class ExecResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool = False


@dataclass(frozen=True, slots=True)
class SandboxHttpRequest:
    method: str
    url: str
    headers: Mapping[str, str] = field(default_factory=dict)
    body: str | None = None
    timeout_s: float = 10.0


@dataclass(frozen=True, slots=True)
class SandboxHttpResponse:
    status: int
    headers: dict[str, str]
    body: str


OutputCallback = Callable[[str], Awaitable[None]]

_HTTP_MARK = "__SKILLPROOF_HTTP_STATUS__:"


class Sandbox(ABC):
    """Connection to an existing sandbox. Use as an async context manager."""

    @abstractmethod
    async def exec(
        self,
        cmd: Sequence[str],
        *,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout_s: float,
        on_output: OutputCallback | None = None,
        max_output_bytes: int = 256 * 1024,
    ) -> ExecResult: ...

    @abstractmethod
    async def put_file(self, path: str, data: bytes) -> None: ...

    @abstractmethod
    async def get_file(self, path: str, *, max_bytes: int) -> bytes: ...

    @abstractmethod
    async def close(self) -> None:
        """Close the connection; the sandbox itself keeps running."""

    async def http_request(self, request: SandboxHttpRequest) -> SandboxHttpResponse:
        """Request to the student's application from inside the sandbox (curl over ``exec``)."""
        cmd = ["curl", "-sS", "-i", "-X", request.method.upper(), "--max-time", str(int(request.timeout_s))]
        for name, value in request.headers.items():
            cmd += ["-H", f"{name}: {value}"]
        if request.body is not None:
            cmd += ["--data-binary", request.body]
        cmd += ["-w", f"\n{_HTTP_MARK}%{{http_code}}", request.url]
        result = await self.exec(["sh", "-c", shlex.join(cmd)], timeout_s=request.timeout_s + 5)
        raw = result.stdout
        status = 0
        if _HTTP_MARK in raw:
            raw, _, code = raw.rpartition(_HTTP_MARK)
            status = int(code.strip() or 0)
        head, _, body = raw.replace("\r\n", "\n").partition("\n\n")
        headers: dict[str, str] = {}
        for line in head.split("\n")[1:]:
            name, sep, value = line.partition(":")
            if sep:
                headers[name.strip().lower()] = value.strip()
        return SandboxHttpResponse(status=status, headers=headers, body=body.rstrip("\n"))

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        await self.close()


class SandboxProvider(ABC):
    kind: SandboxProviderKind

    @abstractmethod
    async def create(self, spec: SandboxSpec) -> SandboxRef: ...

    @abstractmethod
    async def connect(self, ref: SandboxRef) -> Sandbox: ...

    @abstractmethod
    async def destroy(self, ref: SandboxRef) -> None:
        """Idempotent."""

    @abstractmethod
    async def is_alive(self, ref: SandboxRef) -> bool: ...
