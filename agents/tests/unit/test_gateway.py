"""GatewaySandboxClient against a mocked backend gateway (httpx.MockTransport)."""

import json
from uuid import uuid4

import httpx
import pytest

from skillproof_agents.application.dto import SandboxRef
from skillproof_agents.application.interfaces.sandbox import SandboxRequestError, SandboxUnavailableError
from skillproof_agents.infrastructure.sandbox import gateway
from skillproof_agents.infrastructure.sandbox.gateway import GatewaySandboxClient

SANDBOX = SandboxRef(gateway_url="/internal/sandboxes/sb-1", token="tok")  # type: ignore[arg-type]


def patch_transport(monkeypatch: pytest.MonkeyPatch, handler: object) -> list[httpx.Request]:
    seen: list[httpx.Request] = []
    real = httpx.AsyncClient

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)  # type: ignore[operator]

    monkeypatch.setattr(gateway.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(wrapped), **kw))
    return seen


async def test_exec_sends_token_and_run_id_to_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = patch_transport(
        monkeypatch, lambda r: httpx.Response(200, json={"exit_code": 0, "stdout": "ok", "stderr": ""})
    )
    run_id = uuid4()
    client = GatewaySandboxClient(SANDBOX, run_id=run_id, timeout_s=5, backend_url="http://api:8000")
    result = await client.exec(["ls"], cwd=None, timeout_s=5)
    assert result.exit_code == 0
    request = seen[0]
    assert str(request.url) == "http://api:8000/internal/sandboxes/sb-1/exec"
    assert request.headers["Authorization"] == "Bearer tok"
    assert request.headers["X-Agent-Run-ID"] == str(run_id)


@pytest.mark.parametrize("status", [401, 410, 503])
async def test_gateway_errors_are_tool_unavailability(monkeypatch: pytest.MonkeyPatch, status: int) -> None:
    patch_transport(monkeypatch, lambda r: httpx.Response(status, json={"code": "x"}))
    client = GatewaySandboxClient(SANDBOX, run_id=uuid4(), timeout_s=5, backend_url="http://api:8000")
    with pytest.raises(SandboxUnavailableError):
        await client.exec(["ls"], cwd=None, timeout_s=5)


async def test_token_is_never_sent_to_foreign_host(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = patch_transport(monkeypatch, lambda r: httpx.Response(200, json={}))
    foreign = SandboxRef(gateway_url="http://evil.test/internal/sandboxes/1", token="tok")  # type: ignore[arg-type]
    client = GatewaySandboxClient(foreign, run_id=uuid4(), timeout_s=5, backend_url="http://api:8000")
    with pytest.raises(SandboxUnavailableError):
        await client.exec(["ls"], cwd=None, timeout_s=5)
    assert seen == []


async def test_write_and_delete_use_gateway_file_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/files/write"):
            return httpx.Response(200, json={"path": "/workspace/a.py", "size_bytes": 2, "created": True})
        return httpx.Response(200, json={"path": "/workspace/a.py", "type": "file"})

    seen = patch_transport(monkeypatch, handler)
    client = GatewaySandboxClient(SANDBOX, run_id=uuid4(), timeout_s=5, backend_url="http://api:8000")
    written = await client.write_file("/workspace/a.py", "x\n")
    deleted = await client.delete_path("/workspace/a.py", recursive=False)
    assert (written.created, written.size_bytes, deleted.type) == (True, 2, "file")
    assert [r.url.path for r in seen] == [
        "/internal/sandboxes/sb-1/files/write",
        "/internal/sandboxes/sb-1/files/delete",
    ]
    assert json.loads(seen[0].content) == {"path": "/workspace/a.py", "content": "x\n"}
    assert json.loads(seen[1].content) == {"path": "/workspace/a.py", "recursive": False}


async def test_rejected_file_operation_explains_the_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_transport(
        monkeypatch,
        lambda r: httpx.Response(422, json={"code": "sandbox.path.git", "detail": "Каталог .git менять нельзя"}),
    )
    client = GatewaySandboxClient(SANDBOX, run_id=uuid4(), timeout_s=5, backend_url="http://api:8000")
    with pytest.raises(SandboxRequestError, match=r"sandbox\.path\.git.*\.git менять нельзя"):
        await client.delete_path("/workspace/.git", recursive=True)


async def test_deploy_launches_through_the_gateway_route(monkeypatch: pytest.MonkeyPatch) -> None:
    body = {
        "status": "deployed",
        "sandbox_id": "sb-1",
        "attempt_id": "a-1",
        "attempt_number": 2,
        "version": "archive sha256 " + "b" * 64,
        "services": ["api"],
        "log_tail": "Все сервисы запущены: 1",
        "duration_ms": 21000,
    }
    seen = patch_transport(monkeypatch, lambda r: httpx.Response(200, json=body))
    client = GatewaySandboxClient(SANDBOX, run_id=uuid4(), timeout_s=5, backend_url="http://api:8000")
    result = await client.deploy()
    assert str(seen[0].url) == "http://api:8000/internal/sandboxes/sb-1/deploy"
    assert seen[0].method == "POST"
    assert (result.status, result.attempt_number, result.services) == ("deployed", 2, ["api"])
