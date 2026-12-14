"""LocalDockerSandboxProvider on the host Docker daemon: `uv run pytest -m docker`."""

import uuid
from datetime import timedelta

import pytest

from skillproof.application.interfaces.sandbox import SandboxHttpRequest, SandboxSpec
from skillproof.infrastructure.sandbox.local_docker import LocalDockerSandboxProvider

pytestmark = pytest.mark.docker


async def test_sandbox_lifecycle() -> None:
    provider = LocalDockerSandboxProvider("docker:27-dind", "/workspace/repo")
    spec = SandboxSpec(
        attempt_id=uuid.uuid4(), sandbox_id=uuid.uuid4(), cpus=1, memory_mb=1024, disk_mb=2048, ttl=timedelta(minutes=5)
    )
    ref = await provider.create(spec)
    try:
        assert await provider.is_alive(ref)
        async with await provider.connect(ref) as box:
            await box.put_file("/workspace/repo/hello.txt", b"hello sandbox")
            assert await box.get_file("/workspace/repo/hello.txt", max_bytes=5) == b"hello"
            chunks: list[str] = []

            async def collect(chunk: str) -> None:
                chunks.append(chunk)

            result = await box.exec(["sh", "-c", "echo out; echo err >&2; exit 3"], timeout_s=10, on_output=collect)
            assert (result.exit_code, result.stdout.strip(), result.stderr.strip()) == (3, "out", "err")
            assert "".join(chunks)
            slow = await box.exec(["sleep", "5"], timeout_s=1)
            assert slow.timed_out
            # create() must return only once the nested daemon answers: the pipeline runs `docker compose build` next
            nested = await box.exec(["docker", "version", "--format", "{{.Server.Version}}"], timeout_s=20)
            assert nested.exit_code == 0
            assert nested.stdout.strip()
            response = await box.http_request(SandboxHttpRequest(method="GET", url="http://localhost:1/", timeout_s=2))
            assert response.status == 0
    finally:
        await provider.destroy(ref)
    assert not await provider.is_alive(ref)
