"""LocalDockerSandboxProvider (section 7.1): a ``docker:dind`` container per sandbox.

Commands run through the host ``docker`` CLI (``docker exec``). The student's ``docker compose`` runs inside
the nested Docker daemon, isolated from the host daemon.
"""

import asyncio
import shlex
import time
from collections.abc import Mapping, Sequence

import structlog

from skillproof.application.interfaces.sandbox import (
    ExecResult,
    OutputCallback,
    Sandbox,
    SandboxProvider,
    SandboxRef,
    SandboxSpec,
)
from skillproof.domain.submissions.entities import SandboxProviderKind

logger = structlog.get_logger()

DOCKER = "docker"
READY_TIMEOUT_S = 90


async def _run(*args: str, stdin: bytes | None = None, timeout: float = 60) -> tuple[int, bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin), timeout=timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, b"", b"timeout"
    return proc.returncode or 0, out, err


async def _nested_daemon_version(box: Sandbox) -> str:
    """Server version of the Docker daemon inside the sandbox, or an empty string while it is not reachable."""
    result = await box.exec(["docker", "version", "--format", "{{.Server.Version}}"], timeout_s=10)
    return result.stdout.strip() if result.exit_code == 0 else ""


class LocalDockerSandbox(Sandbox):
    def __init__(self, container: str) -> None:
        self._container = container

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
        args = [DOCKER, "exec"]
        if cwd:
            args += ["-w", cwd]
        for key, value in (env or {}).items():
            args += ["-e", f"{key}={value}"]
        args += [self._container, *cmd]
        started = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            *args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        buffers: dict[str, bytearray] = {"stdout": bytearray(), "stderr": bytearray()}

        async def pump(name: str, stream: asyncio.StreamReader | None) -> None:
            if stream is None:
                return
            while chunk := await stream.read(4096):
                buf = buffers[name]
                if len(buf) < max_output_bytes:
                    buf.extend(chunk[: max_output_bytes - len(buf)])
                if on_output is not None:
                    await on_output(chunk.decode("utf-8", errors="replace"))

        timed_out = False
        pumps = asyncio.gather(pump("stdout", proc.stdout), pump("stderr", proc.stderr))
        try:
            await asyncio.wait_for(asyncio.shield(pumps), timeout=timeout_s)
            await proc.wait()
        except TimeoutError:
            timed_out = True
            proc.kill()
            await proc.wait()
            pumps.cancel()
        return ExecResult(
            exit_code=124 if timed_out else (proc.returncode or 0),
            stdout=buffers["stdout"].decode("utf-8", errors="replace"),
            stderr=buffers["stderr"].decode("utf-8", errors="replace"),
            duration_ms=int((time.monotonic() - started) * 1000),
            timed_out=timed_out,
        )

    async def put_file(self, path: str, data: bytes) -> None:
        code, _, err = await _run(
            DOCKER,
            "exec",
            "-i",
            self._container,
            "sh",
            "-c",
            f'mkdir -p "$(dirname {shlex.quote(path)})" && cat > {shlex.quote(path)}',
            stdin=data,
        )
        if code != 0:
            raise RuntimeError(f"put_file failed: {err.decode(errors='replace')[:200]}")

    async def get_file(self, path: str, *, max_bytes: int) -> bytes:
        code, out, err = await _run(
            DOCKER, "exec", self._container, "sh", "-c", f"head -c {int(max_bytes)} {shlex.quote(path)}", timeout=120
        )
        if code != 0:
            raise FileNotFoundError(err.decode(errors="replace")[:200])
        return out

    async def close(self) -> None:
        return None


class LocalDockerSandboxProvider(SandboxProvider):
    kind = SandboxProviderKind.LOCAL_DOCKER

    def __init__(self, image: str, workdir: str) -> None:
        self._image = image
        self._workdir = workdir

    async def create(self, spec: SandboxSpec) -> SandboxRef:
        name = f"skillproof-sbx-{spec.sandbox_id}"
        args = [
            DOCKER,
            "run",
            "-d",
            "--privileged",
            "--name",
            name,
            "--label",
            f"skillproof.sandbox={spec.sandbox_id}",
            "--cpus",
            str(spec.cpus),
            "--memory",
            f"{spec.memory_mb}m",
            "-v",
            f"{name}:/var/lib/docker",
            "-e",
            "DOCKER_TLS_CERTDIR=",
        ]
        for key, value in spec.labels.items():
            args += ["--label", f"{key}={value}"]
        args.append(self._image)
        code, _, err = await _run(*args, timeout=300)
        if code != 0:
            raise RuntimeError(f"docker run failed: {err.decode(errors='replace')[:300]}")
        box = LocalDockerSandbox(name)
        deadline = time.monotonic() + READY_TIMEOUT_S
        while True:
            # `docker info --format` exits 0 even when the daemon is unreachable: wait for a non-empty server version.
            # dockerd in docker:27-dind takes ~15 s to start (deliberate delay for TCP without TLS).
            if await _nested_daemon_version(box):
                break
            if time.monotonic() > deadline:
                await self.destroy(SandboxRef(self.kind, name, self._workdir))
                raise RuntimeError("nested docker daemon did not start")
            await asyncio.sleep(1)
        tools = await box.exec(
            ["sh", "-c", "command -v git >/dev/null && command -v curl >/dev/null || apk add --no-cache git curl"],
            timeout_s=120,
        )
        if tools.exit_code != 0:
            logger.warning("sandbox_tools_missing", stderr=tools.stderr[-200:])
        logger.info("sandbox_created", sandbox_id=str(spec.sandbox_id), container=name, image=self._image)
        return SandboxRef(provider=self.kind, external_ref=name, workdir=self._workdir)

    async def connect(self, ref: SandboxRef) -> Sandbox:
        return LocalDockerSandbox(ref.external_ref)

    async def destroy(self, ref: SandboxRef) -> None:
        await _run(DOCKER, "rm", "-f", "-v", ref.external_ref, timeout=120)
        await _run(DOCKER, "volume", "rm", "-f", ref.external_ref, timeout=60)

    async def is_alive(self, ref: SandboxRef) -> bool:
        code, out, _ = await _run(DOCKER, "inspect", "-f", "{{.State.Running}}", ref.external_ref, timeout=20)
        return code == 0 and out.strip() == b"true"
