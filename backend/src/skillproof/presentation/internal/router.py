"""``/internal/sandboxes``: sandbox gateway for the agent service (section 7.3). Not part of ``/api``."""

import json
import time
import uuid
from typing import Annotated, Any

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Header, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field

from skillproof.application.interfaces.sandbox import SandboxHttpRequest
from skillproof.application.pipeline.gateway import SandboxGatewayService

router = APIRouter(prefix="/internal/sandboxes", route_class=DishkaRoute, include_in_schema=False)

Authorization = Annotated[str | None, Header()]
AgentRunId = Annotated[str | None, Header(alias="X-Agent-Run-ID")]


class _Body(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ExecBody(_Body):
    cmd: list[str] = Field(min_length=1)
    cwd: str | None = None
    timeout_s: float = 60


class ExecResponse(BaseModel):
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    duration_ms: int


class ReadBody(_Body):
    path: str
    max_bytes: int = 256 * 1024


class ReadResponse(BaseModel):
    path: str
    content: str
    size_bytes: int
    truncated: bool


class ListBody(_Body):
    path: str = "."
    depth: int = 2


class ListEntry(BaseModel):
    path: str
    type: str
    size: int | None = None


class ListResponse(BaseModel):
    entries: list[ListEntry]


class WriteBody(_Body):
    path: str
    content: str


class WriteResponse(BaseModel):
    path: str
    size_bytes: int
    created: bool


class DeleteBody(_Body):
    path: str
    recursive: bool = False


class DeleteResponse(BaseModel):
    path: str
    type: str


class HttpBody(_Body):
    """``url`` (absolute) or ``path`` (``/health``, ``:8080/health``) relative to ``http://localhost``."""

    method: str = "GET"
    url: str | None = None
    path: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    body: str | None = None
    json_body: Any = Field(default=None, alias="json")
    timeout_s: float = 10

    def target(self) -> str:
        raw = (self.url or self.path or "/").strip()
        if raw.startswith(("http://", "https://")):
            return raw
        return "http://localhost" + (raw if raw.startswith((":", "/")) else "/" + raw)


class HttpResponse(BaseModel):
    status: int
    headers: dict[str, str]
    body: str
    elapsed_ms: int


class DeployResponse(BaseModel):
    status: str
    sandbox_id: uuid.UUID
    attempt_id: uuid.UUID
    attempt_number: int
    version: str
    services: list[str]
    log_tail: str
    duration_ms: int
    reason: str | None = None


def _token(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


@router.post("/{sandbox_id}/deploy")
async def deploy(
    sandbox_id: uuid.UUID,
    gateway: FromDishka[SandboxGatewayService],
    authorization: Authorization = None,
    agent_run_id: AgentRunId = None,
) -> DeployResponse:
    """Launch the attempt's checked version from scratch (agent tool ``app_deploy``), also from a stopped sandbox."""
    report = await gateway.deploy(_token(authorization), sandbox_id, agent_run_id)
    return DeployResponse(
        status=report.status,
        sandbox_id=report.sandbox_id,
        attempt_id=report.attempt_id,
        attempt_number=report.attempt_number,
        version=report.version,
        services=report.services,
        log_tail=report.log_tail,
        duration_ms=report.duration_ms,
        reason=report.reason,
    )


@router.post("/{sandbox_id}/exec")
async def exec_command(
    sandbox_id: uuid.UUID,
    body: ExecBody,
    gateway: FromDishka[SandboxGatewayService],
    authorization: Authorization = None,
    agent_run_id: AgentRunId = None,
) -> ExecResponse:
    result = await gateway.exec(_token(authorization), sandbox_id, body.cmd, body.cwd, body.timeout_s, agent_run_id)
    return ExecResponse(
        exit_code=result.exit_code,
        stdout=result.stdout,
        stderr=result.stderr,
        timed_out=result.timed_out,
        duration_ms=result.duration_ms,
    )


@router.post("/{sandbox_id}/files/read")
async def read_file(
    sandbox_id: uuid.UUID,
    body: ReadBody,
    gateway: FromDishka[SandboxGatewayService],
    authorization: Authorization = None,
    agent_run_id: AgentRunId = None,
) -> ReadResponse:
    content = await gateway.read_file(_token(authorization), sandbox_id, body.path, body.max_bytes, agent_run_id)
    return ReadResponse(
        path=content.path, content=content.content, size_bytes=content.size_bytes, truncated=content.truncated
    )


@router.post("/{sandbox_id}/files/list")
async def list_files(
    sandbox_id: uuid.UUID,
    body: ListBody,
    gateway: FromDishka[SandboxGatewayService],
    authorization: Authorization = None,
    agent_run_id: AgentRunId = None,
) -> ListResponse:
    entries = await gateway.list_files(_token(authorization), sandbox_id, body.path, body.depth, agent_run_id)
    return ListResponse(entries=[ListEntry(path=e.path, type=e.type) for e in entries])


@router.post("/{sandbox_id}/files/write")
async def write_file(
    sandbox_id: uuid.UUID,
    body: WriteBody,
    gateway: FromDishka[SandboxGatewayService],
    authorization: Authorization = None,
    agent_run_id: AgentRunId = None,
) -> WriteResponse:
    written = await gateway.write_file(_token(authorization), sandbox_id, body.path, body.content, agent_run_id)
    return WriteResponse(path=written.path, size_bytes=written.size_bytes, created=written.created)


@router.post("/{sandbox_id}/files/delete")
async def delete_file(
    sandbox_id: uuid.UUID,
    body: DeleteBody,
    gateway: FromDishka[SandboxGatewayService],
    authorization: Authorization = None,
    agent_run_id: AgentRunId = None,
) -> DeleteResponse:
    deleted = await gateway.delete_path(_token(authorization), sandbox_id, body.path, body.recursive, agent_run_id)
    return DeleteResponse(path=deleted.path, type=deleted.type)


@router.post("/{sandbox_id}/http")
async def http_request(
    sandbox_id: uuid.UUID,
    body: HttpBody,
    gateway: FromDishka[SandboxGatewayService],
    authorization: Authorization = None,
    agent_run_id: AgentRunId = None,
) -> HttpResponse:
    headers = dict(body.headers)
    payload = body.body
    if body.json_body is not None:
        payload = json.dumps(body.json_body, ensure_ascii=False)
        headers.setdefault("Content-Type", "application/json")
    request = SandboxHttpRequest(
        method=body.method.upper(), url=body.target(), headers=headers, body=payload, timeout_s=body.timeout_s
    )
    started = time.monotonic()
    response = await gateway.http(_token(authorization), sandbox_id, request, agent_run_id)
    elapsed_ms = int((time.monotonic() - started) * 1000)
    return HttpResponse(status=response.status, headers=response.headers, body=response.body, elapsed_ms=elapsed_ms)


@router.get("/{sandbox_id}/logs", response_class=PlainTextResponse)
async def logs(
    sandbox_id: uuid.UUID,
    gateway: FromDishka[SandboxGatewayService],
    lines: Annotated[int | None, Query(ge=1, le=2000)] = None,
    tail: Annotated[int | None, Query(ge=1, le=2000)] = None,
    authorization: Authorization = None,
    agent_run_id: AgentRunId = None,
) -> str:
    return await gateway.logs(_token(authorization), sandbox_id, tail or lines or 200, agent_run_id)
