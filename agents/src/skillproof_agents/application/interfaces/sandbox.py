"""Sandbox access through the backend gateway (docs/agents/prd.md, section 6)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from skillproof_agents.application.dto import SandboxRef


class SandboxUnavailableError(Exception):
    """Gateway answered 401/410/503 or is unreachable: a tool failure, not a run failure."""

    def __init__(self, reason: str, *, status_code: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code


class SandboxRequestError(Exception):
    """Gateway rejected the request (validation, limits)."""


@dataclass(slots=True)
class ExecResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False


@dataclass(slots=True)
class FileEntry:
    path: str
    type: str
    size: int | None = None


@dataclass(slots=True)
class FileContent:
    path: str
    content: str
    truncated: bool = False


@dataclass(slots=True)
class WriteResult:
    path: str
    size_bytes: int
    created: bool


@dataclass(slots=True)
class DeleteResult:
    path: str
    type: str


@dataclass(slots=True)
class HttpResult:
    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: str = ""
    elapsed_ms: int | None = None


@dataclass(slots=True)
class DeployResult:
    """Launch of the selected attempt's version from its stored snapshot (gateway ``POST /deploy``)."""

    status: str  # deployed | failed
    attempt_id: str
    attempt_number: int
    version: str
    services: list[str] = field(default_factory=list)
    log_tail: str = ""
    duration_ms: int | None = None
    reason: str | None = None


class SandboxClient(ABC):
    @property
    @abstractmethod
    def workdir(self) -> str: ...

    @abstractmethod
    async def exec(self, cmd: list[str], *, cwd: str | None, timeout_s: int) -> ExecResult: ...

    @abstractmethod
    async def read_file(self, path: str, *, max_bytes: int) -> FileContent: ...

    @abstractmethod
    async def list_files(self, path: str, *, depth: int) -> list[FileEntry]: ...

    @abstractmethod
    async def write_file(self, path: str, content: str) -> WriteResult:
        """Create or overwrite a text file inside the workdir (parent directories are created)."""

    @abstractmethod
    async def delete_path(self, path: str, *, recursive: bool) -> DeleteResult:
        """Delete a file or directory inside the workdir; a non-empty directory needs ``recursive``."""

    @abstractmethod
    async def http_request(
        self,
        *,
        method: str,
        path: str,
        headers: dict[str, str],
        json_body: Any | None,
        body: str | None,
        timeout_s: int,
    ) -> HttpResult: ...

    @abstractmethod
    async def logs(self, *, tail: int) -> str: ...

    @abstractmethod
    async def deploy(self) -> DeployResult:
        """Launch the attempt's checked version from scratch; works on a stopped sandbox too."""


class SandboxClientFactory(ABC):
    @abstractmethod
    def create(self, sandbox: SandboxRef, *, run_id: UUID) -> SandboxClient: ...
