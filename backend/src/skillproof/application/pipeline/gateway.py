"""Sandbox gateway for the agent service (section 7.3)."""

import posixpath
import shlex
import time
import uuid
from dataclasses import dataclass, replace
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit

import structlog

from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.events import EventPublisher, chat_channel
from skillproof.application.interfaces.sandbox import (
    ExecResult,
    Sandbox,
    SandboxHttpRequest,
    SandboxHttpResponse,
    SandboxProvider,
    SandboxRef,
)
from skillproof.application.interfaces.security import TokenService
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.pipeline.compose import parse_compose_ps, published_ports
from skillproof.application.pipeline.runner import DeployFailedError, DeployReport, PipelineService
from skillproof.application.submissions.common import notify_submission
from skillproof.config import Settings
from skillproof.domain.common.errors import (
    AuthenticationError,
    GoneError,
    NotReadyError,
    PayloadTooLargeError,
    ValidationError,
)
from skillproof.domain.submissions.entities import Sandbox as SandboxRecord
from skillproof.domain.submissions.entities import SandboxStatus

logger = structlog.get_logger()

MAX_EXEC_TIMEOUT_S = 300.0
MAX_OUTPUT_BYTES = 64 * 1024
MAX_READ_BYTES = 512 * 1024
MAX_LIST_ENTRIES = 5000
MAX_LOG_LINES = 2000
MAX_WRITE_BYTES = 256 * 1024


@dataclass(frozen=True, slots=True)
class FileContent:
    path: str
    content: str
    size_bytes: int
    truncated: bool


@dataclass(frozen=True, slots=True)
class FileEntry:
    path: str
    type: str


@dataclass(frozen=True, slots=True)
class WrittenFile:
    path: str
    size_bytes: int
    created: bool


@dataclass(frozen=True, slots=True)
class DeletedPath:
    path: str
    type: str


async def _path_kind(box: Sandbox, path: str) -> str | None:
    """``dir``, ``file`` or ``None`` when nothing exists at ``path``."""
    probe = await box.exec(
        ["sh", "-c", 'if [ -d "$1" ]; then echo dir; elif [ -e "$1" ]; then echo file; fi', "_", path], timeout_s=30
    )
    return probe.stdout.strip() or None


class SandboxGatewayService:
    def __init__(
        self,
        uow: UnitOfWork,
        provider: SandboxProvider,
        tokens: TokenService,
        clock: Clock,
        settings: Settings,
        pipeline: PipelineService,
        events: EventPublisher,
    ) -> None:
        self._uow = uow
        self._provider = provider
        self._tokens = tokens
        self._clock = clock
        self._settings = settings
        self._pipeline = pipeline
        self._events = events

    async def deploy(self, token: str | None, sandbox_id: uuid.UUID, agent_run_id: str | None) -> DeployReport:
        """Launch the selected attempt's checked version in its sandbox (agent tool ``app_deploy``).

        Unlike the other operations it works on a stopped or failed sandbox: that is what it is for. The token
        decides everything: the sandbox and the attempt come from its claims, never from the request body, so
        the agent can launch only the environment of the attempt the chat is bound to.
        """
        if not token:
            raise AuthenticationError("sandbox.token.missing", "Нужен токен песочницы")
        claims = self._tokens.decode_sandbox_token(token)
        if claims.sandbox_id != sandbox_id:
            raise AuthenticationError("sandbox.token.wrong_sandbox", "Токен выдан на другую песочницу")
        sandbox = await self._uow.sandboxes.get(sandbox_id)
        attempt = await self._uow.attempts.get(claims.attempt_id)
        if sandbox is None or attempt is None or sandbox.attempt_id != attempt.id:
            raise GoneError("sandbox.gone", "Песочница удалена")
        chat = await self._uow.agent_chats.get_for_attempt(attempt.id)
        submission = await self._uow.submissions.get(attempt.submission_id)

        async def on_status(status: str) -> None:
            if chat is not None:
                await self._events.publish(chat_channel(chat.id), "sandbox.status", {"status": status})
            if submission is not None:
                await notify_submission(
                    self._events, submission, "sandbox.status", {"status": status}, teacher_only=True, row_changed=False
                )

        try:
            report = await self._pipeline.deploy_in_place(sandbox, attempt, on_status)
        except DeployFailedError as exc:
            logger.info(
                "sandbox_gateway_deploy",
                sandbox_id=str(sandbox_id),
                attempt_id=str(attempt.id),
                agent_run_id=agent_run_id,
                status="failed",
            )
            # A failed build or launch is a result for the agent (with the log), not a gateway error.
            return DeployReport(
                sandbox_id=sandbox_id,
                attempt_id=attempt.id,
                attempt_number=attempt.number,
                version=await self._pipeline.version_label(attempt),
                services=[],
                log_tail=exc.log_tail,
                duration_ms=exc.duration_ms,
                status="failed",
                reason=exc.reason,
            )
        logger.info(
            "sandbox_gateway_deploy",
            sandbox_id=str(sandbox_id),
            attempt_id=str(attempt.id),
            agent_run_id=agent_run_id,
            status="deployed",
            version=report.version,
            duration_ms=report.duration_ms,
        )
        return report

    async def authorize(self, token: str | None, sandbox_id: uuid.UUID) -> tuple[SandboxRecord, SandboxRef]:
        if not token:
            raise AuthenticationError("sandbox.token.missing", "Нужен токен песочницы")
        claims = self._tokens.decode_sandbox_token(token)
        if claims.sandbox_id != sandbox_id:
            raise AuthenticationError("sandbox.token.wrong_sandbox", "Токен выдан на другую песочницу")
        sandbox = await self._uow.sandboxes.get(sandbox_id)
        if sandbox is None or sandbox.attempt_id != claims.attempt_id:
            raise GoneError("sandbox.gone", "Песочница удалена")
        if sandbox.status in {SandboxStatus.STOPPED, SandboxStatus.FAILED}:
            raise GoneError("sandbox.gone", "Песочница удалена")
        if sandbox.status is not SandboxStatus.DEPLOYED or sandbox.external_ref is None:
            raise NotReadyError("sandbox.not_ready", "Песочница поднимается")
        sandbox.expires_at = self._clock.now() + timedelta(seconds=self._settings.sandbox_ttl_s)
        await self._uow.commit()
        workdir = sandbox.workdir or self._settings.sandbox_workdir
        return sandbox, SandboxRef(provider=sandbox.provider, external_ref=sandbox.external_ref, workdir=workdir)

    async def exec(
        self,
        token: str | None,
        sandbox_id: uuid.UUID,
        cmd: list[str],
        cwd: str | None,
        timeout_s: float,
        agent_run_id: str | None,
    ) -> ExecResult:
        sandbox, ref = await self.authorize(token, sandbox_id)
        if not cmd:
            raise ValidationError("sandbox.exec.empty", "Пустая команда", {"cmd": "required"})
        workdir = self._inside(ref, cwd or ref.workdir)
        timeout = min(max(timeout_s, 1.0), MAX_EXEC_TIMEOUT_S)
        started = time.monotonic()
        async with await self._provider.connect(ref) as box:
            result = await box.exec(cmd, cwd=workdir, timeout_s=timeout, max_output_bytes=MAX_OUTPUT_BYTES)
        logger.info(
            "sandbox_gateway_exec",
            sandbox_id=str(sandbox.id),
            agent_run_id=agent_run_id,
            command=shlex.join(cmd)[:200],
            exit_code=result.exit_code,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        return result

    async def read_file(
        self, token: str | None, sandbox_id: uuid.UUID, path: str, max_bytes: int, agent_run_id: str | None
    ) -> FileContent:
        sandbox, ref = await self.authorize(token, sandbox_id)
        full = self._inside(ref, path)
        limit = min(max(max_bytes, 1), MAX_READ_BYTES)
        async with await self._provider.connect(ref) as box:
            try:
                data = await box.get_file(full, max_bytes=limit + 1)
            except FileNotFoundError as exc:
                # 422, not 404: for the agent 404 means "no such sandbox", a missing file is a request error.
                raise ValidationError("sandbox.file.not_found", "Файл не найден", {"path": "not_found"}) from exc
        logger.info("sandbox_gateway_read", sandbox_id=str(sandbox.id), agent_run_id=agent_run_id, path=full[:200])
        return FileContent(
            path=full,
            content=data[:limit].decode("utf-8", errors="replace"),
            size_bytes=len(data[:limit]),
            truncated=len(data) > limit,
        )

    async def list_files(
        self, token: str | None, sandbox_id: uuid.UUID, path: str, depth: int, agent_run_id: str | None
    ) -> list[FileEntry]:
        sandbox, ref = await self.authorize(token, sandbox_id)
        root = self._inside(ref, path or ref.workdir)
        depth = min(max(depth, 1), 10)
        entries: list[FileEntry] = []
        async with await self._provider.connect(ref) as box:
            for kind, flag in (("dir", "d"), ("file", "f")):
                result = await box.exec(
                    ["find", root, "-maxdepth", str(depth), "-type", flag, "-not", "-path", "*/.git/*"],
                    cwd=ref.workdir,
                    timeout_s=30,
                )
                for line in result.stdout.splitlines()[:MAX_LIST_ENTRIES]:
                    if line and line != root and "/.git" not in line[len(root) :]:
                        entries.append(FileEntry(path=line, type=kind))
        logger.info("sandbox_gateway_list", sandbox_id=str(sandbox.id), agent_run_id=agent_run_id, path=root[:200])
        return sorted(entries, key=lambda e: e.path)

    async def write_file(
        self, token: str | None, sandbox_id: uuid.UUID, path: str, content: str, agent_run_id: str | None
    ) -> WrittenFile:
        """Create or overwrite a text file inside the workdir; parent directories are created."""
        sandbox, ref = await self.authorize(token, sandbox_id)
        full = self._mutable(ref, path)
        data = content.encode("utf-8")
        if len(data) > MAX_WRITE_BYTES:
            raise PayloadTooLargeError("sandbox.file.too_large", f"Файл больше {MAX_WRITE_BYTES // 1024} КБ")
        async with await self._provider.connect(ref) as box:
            kind = await _path_kind(box, full)
            if kind == "dir":
                raise ValidationError("sandbox.file.is_directory", "По этому пути каталог", {"path": "directory"})
            await box.put_file(full, data)
        logger.info(
            "sandbox_gateway_write",
            sandbox_id=str(sandbox.id),
            agent_run_id=agent_run_id,
            path=full[:200],
            size_bytes=len(data),
        )
        return WrittenFile(path=full, size_bytes=len(data), created=kind != "file")

    async def delete_path(
        self, token: str | None, sandbox_id: uuid.UUID, path: str, recursive: bool, agent_run_id: str | None
    ) -> DeletedPath:
        """Delete a file, an empty directory or, with ``recursive``, a directory tree inside the workdir."""
        sandbox, ref = await self.authorize(token, sandbox_id)
        full = self._mutable(ref, path)
        async with await self._provider.connect(ref) as box:
            kind = await _path_kind(box, full)
            if kind is None:
                raise ValidationError("sandbox.file.not_found", "Файл не найден", {"path": "not_found"})
            if kind == "file":
                cmd = ["rm", "-f", "--", full]
            elif recursive:
                cmd = ["rm", "-rf", "--", full]
            else:
                cmd = ["rmdir", "--", full]
            result = await box.exec(cmd, cwd=ref.workdir, timeout_s=60)
        if result.exit_code != 0:
            raise ValidationError(
                "sandbox.file.delete_failed", result.stderr.strip()[:200] or "Не удалось удалить", {"path": "failed"}
            )
        logger.info(
            "sandbox_gateway_delete", sandbox_id=str(sandbox.id), agent_run_id=agent_run_id, path=full[:200], type=kind
        )
        return DeletedPath(path=full, type=kind)

    async def http(
        self, token: str | None, sandbox_id: uuid.UUID, request: SandboxHttpRequest, agent_run_id: str | None
    ) -> SandboxHttpResponse:
        sandbox, ref = await self.authorize(token, sandbox_id)
        async with await self._provider.connect(ref) as box:
            request = await self._with_app_port(box, ref, request)
            response = await box.http_request(request)
        logger.info(
            "sandbox_gateway_http",
            sandbox_id=str(sandbox.id),
            agent_run_id=agent_run_id,
            method=request.method,
            url=request.url[:200],
            status=response.status,
        )
        return response

    async def logs(self, token: str | None, sandbox_id: uuid.UUID, lines: int, agent_run_id: str | None) -> str:
        sandbox, ref = await self.authorize(token, sandbox_id)
        tail = min(max(lines, 1), MAX_LOG_LINES)
        async with await self._provider.connect(ref) as box:
            result = await box.exec(
                ["docker", "compose", "logs", "--no-color", "--tail", str(tail)],
                cwd=ref.workdir,
                timeout_s=60,
                max_output_bytes=MAX_OUTPUT_BYTES * 4,
            )
        logger.info(
            "sandbox_gateway_logs", sandbox_id=str(sandbox.id), agent_run_id=agent_run_id, exit_code=result.exit_code
        )
        return result.stdout + result.stderr

    @staticmethod
    async def _with_app_port(box: Sandbox, ref: SandboxRef, request: SandboxHttpRequest) -> SandboxHttpRequest:
        """``/users`` without a port goes to the port the student's app publishes, not to port 80.

        The agent does not know the port; the app declares it in ``docker-compose.yml``. An explicit port
        (``:8080/users``) or an absolute URL is left as is.
        """
        parts = urlsplit(request.url)
        if parts.hostname != "localhost" or parts.port is not None:
            return request
        ps = await box.exec(["docker", "compose", "ps", "--format", "json"], cwd=ref.workdir, timeout_s=30)
        ports = published_ports(parse_compose_ps(ps.stdout))
        if not ports or 80 in ports:
            return request
        url = urlunsplit((parts.scheme, f"localhost:{ports[0]}", parts.path, parts.query, parts.fragment))
        return replace(request, url=url)

    @staticmethod
    def _inside(ref: SandboxRef, path: str) -> str:
        """Resolve ``path`` against the workdir and forbid escaping it."""
        full = posixpath.normpath(posixpath.join(ref.workdir, path))
        if full != ref.workdir and not full.startswith(ref.workdir.rstrip("/") + "/"):
            raise ValidationError("sandbox.path.outside_workdir", "Путь вне рабочего каталога", {"path": "outside"})
        return full

    @classmethod
    def _mutable(cls, ref: SandboxRef, path: str) -> str:
        """Path that may be written or deleted: inside the workdir, not the workdir itself, not in ``.git``.

        ``.git`` stays untouched so the checked-out submission version can always be identified.
        """
        full = cls._inside(ref, path)
        relative = full[len(ref.workdir.rstrip("/")) + 1 :]
        if full == ref.workdir or not relative:
            raise ValidationError("sandbox.path.workdir", "Нельзя изменить сам рабочий каталог", {"path": "workdir"})
        if ".git" in relative.split("/"):
            raise ValidationError("sandbox.path.git", "Каталог .git менять нельзя", {"path": "git"})
        return full
