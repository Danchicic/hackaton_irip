"""SandboxClient over the backend gateway /internal/sandboxes/{id} (docs/backend/prd.md, 7.3)."""

from typing import Any
from uuid import UUID

import httpx

from skillproof_agents.application.dto import SandboxRef
from skillproof_agents.application.interfaces.sandbox import (
    DeleteResult,
    DeployResult,
    ExecResult,
    FileContent,
    FileEntry,
    HttpResult,
    SandboxClient,
    SandboxClientFactory,
    SandboxRequestError,
    SandboxUnavailableError,
    WriteResult,
)

# Gateway answers that mean "sandbox is not usable right now": a tool failure, not a run failure.
UNAVAILABLE_STATUSES = {
    401: "token_invalid",
    403: "forbidden",
    404: "sandbox.not_found",
    410: "sandbox.gone",
    503: "sandbox.not_ready",
}


class GatewaySandboxClient(SandboxClient):
    """`gateway_url` is the sandbox base URL, e.g. http://api:8000/internal/sandboxes/{id}.

    A relative URL (`/internal/sandboxes/{id}`) is resolved against BACKEND_URL. An absolute URL must
    point at the backend: the sandbox token is never sent to any other host.
    """

    def __init__(self, sandbox: SandboxRef, *, run_id: UUID, timeout_s: float, backend_url: str) -> None:
        backend = httpx.URL(backend_url)
        base = (
            backend.join(sandbox.gateway_url) if sandbox.gateway_url.startswith("/") else httpx.URL(sandbox.gateway_url)
        )
        self._foreign = (base.scheme, base.host, base.port) != (backend.scheme, backend.host, backend.port)
        self._base = str(base).rstrip("/")
        self._workdir = sandbox.workdir.rstrip("/") or "/"
        self._headers = {
            "Authorization": f"Bearer {sandbox.token.get_secret_value()}",
            "X-Agent-Run-ID": str(run_id),
        }
        self._timeout = timeout_s

    @property
    def workdir(self) -> str:
        return self._workdir

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: Any | None = None,
        params: dict[str, Any] | None = None,
        timeout_s: float | None = None,
    ) -> httpx.Response:
        if self._foreign:
            raise SandboxUnavailableError("sandbox.foreign_gateway")
        timeout = (timeout_s or 0) + self._timeout
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.request(
                    method, f"{self._base}{path}", json=json, params=params, headers=self._headers
                )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise SandboxUnavailableError(f"шлюз недоступен ({type(exc).__name__})") from exc
        if response.status_code in UNAVAILABLE_STATUSES:
            code = _error_code(response) or UNAVAILABLE_STATUSES[response.status_code]
            raise SandboxUnavailableError(f"{response.status_code} {code}", status_code=response.status_code)
        if response.status_code >= 500:
            raise SandboxUnavailableError(f"шлюз ответил {response.status_code}", status_code=response.status_code)
        if response.status_code >= 400:
            detail = _error_detail(response)
            raise SandboxRequestError(
                f"шлюз отклонил запрос: {response.status_code} {_error_code(response) or ''}"
                + (f" ({detail})" if detail else "")
            )
        return response

    async def exec(self, cmd: list[str], *, cwd: str | None, timeout_s: int) -> ExecResult:
        response = await self._request(
            "POST", "/exec", json={"cmd": cmd, "cwd": cwd or self._workdir, "timeout_s": timeout_s}, timeout_s=timeout_s
        )
        data = response.json()
        return ExecResult(
            exit_code=int(data.get("exit_code", -1)),
            stdout=str(data.get("stdout") or ""),
            stderr=str(data.get("stderr") or ""),
            timed_out=bool(data.get("timed_out")),
        )

    async def read_file(self, path: str, *, max_bytes: int) -> FileContent:
        response = await self._request("POST", "/files/read", json={"path": path, "max_bytes": max_bytes})
        data = response.json()
        return FileContent(path=path, content=str(data.get("content") or ""), truncated=bool(data.get("truncated")))

    async def list_files(self, path: str, *, depth: int) -> list[FileEntry]:
        response = await self._request("POST", "/files/list", json={"path": path, "depth": depth})
        data = response.json()
        items = (data.get("entries") or data.get("files") or []) if isinstance(data, dict) else (data or [])
        entries: list[FileEntry] = []
        for item in items:
            if isinstance(item, str):
                entries.append(FileEntry(path=item.rstrip("/"), type="dir" if item.endswith("/") else "file"))
            else:
                entries.append(
                    FileEntry(path=str(item["path"]), type=str(item.get("type", "file")), size=item.get("size"))
                )
        return entries

    async def write_file(self, path: str, content: str) -> WriteResult:
        response = await self._request("POST", "/files/write", json={"path": path, "content": content})
        data = response.json()
        return WriteResult(
            path=str(data.get("path") or path),
            size_bytes=int(data.get("size_bytes", len(content.encode()))),
            created=bool(data.get("created")),
        )

    async def delete_path(self, path: str, *, recursive: bool) -> DeleteResult:
        response = await self._request("POST", "/files/delete", json={"path": path, "recursive": recursive})
        data = response.json()
        return DeleteResult(path=str(data.get("path") or path), type=str(data.get("type") or "file"))

    async def http_request(
        self,
        *,
        method: str,
        path: str,
        headers: dict[str, str],
        json_body: Any | None,
        body: str | None,
        timeout_s: int,
    ) -> HttpResult:
        payload: dict[str, Any] = {"method": method, "path": path, "headers": headers, "timeout_s": timeout_s}
        if json_body is not None:
            payload["json"] = json_body
        if body is not None:
            payload["body"] = body
        response = await self._request("POST", "/http", json=payload, timeout_s=timeout_s)
        data = response.json()
        raw_body = data.get("body", "")
        if not isinstance(raw_body, str):
            import json

            raw_body = json.dumps(raw_body, ensure_ascii=False)
        return HttpResult(
            status=int(data.get("status", data.get("status_code", 0))),
            headers={str(k): str(v) for k, v in (data.get("headers") or {}).items()},
            body=raw_body,
            elapsed_ms=data.get("elapsed_ms"),
        )

    async def deploy(self) -> DeployResult:
        # A launch rebuilds the VM and the project: it takes as long as the first deployment.
        response = await self._request("POST", "/deploy", timeout_s=DEPLOY_TIMEOUT_S)
        return _deploy_result(response.json())

    async def logs(self, *, tail: int) -> str:
        response = await self._request("GET", "/logs", params={"tail": tail})
        if "application/json" in response.headers.get("content-type", ""):
            data = response.json()
            if isinstance(data, dict):
                lines = data.get("lines")
                if isinstance(lines, list):
                    return "\n".join(str(x) for x in lines)
                return str(data.get("logs") or data.get("text") or "")
            return "\n".join(str(x) for x in data)
        return response.text


DEPLOY_TIMEOUT_S = 600


def _deploy_result(data: dict[str, Any]) -> DeployResult:
    return DeployResult(
        status=str(data.get("status") or "failed"),
        attempt_id=str(data.get("attempt_id") or ""),
        attempt_number=int(data.get("attempt_number") or 0),
        version=str(data.get("version") or ""),
        services=[str(s) for s in data.get("services") or []],
        log_tail=str(data.get("log_tail") or ""),
        duration_ms=data.get("duration_ms"),
        reason=data.get("reason"),
    )


def _error_code(response: httpx.Response) -> str | None:
    try:
        data = response.json()
    except ValueError:
        return None
    return str(data.get("code")) if isinstance(data, dict) and data.get("code") else None


def _error_detail(response: httpx.Response) -> str | None:
    try:
        data = response.json()
    except ValueError:
        return None
    detail = data.get("detail") if isinstance(data, dict) else None
    return str(detail)[:200] if isinstance(detail, str) and detail else None


class GatewaySandboxClientFactory(SandboxClientFactory):
    def __init__(self, timeout_s: float, backend_url: str) -> None:
        self._timeout = timeout_s
        self._backend_url = backend_url

    def create(self, sandbox: SandboxRef, *, run_id: UUID) -> SandboxClient:
        return GatewaySandboxClient(sandbox, run_id=run_id, timeout_s=self._timeout, backend_url=self._backend_url)
