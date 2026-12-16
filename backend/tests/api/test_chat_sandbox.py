"""Story 4: the teacher chat does not launch the work by itself; the agent launches the selected attempt's
version through the gateway (`POST /internal/sandboxes/{id}/deploy`) and only that attempt's environment."""

import io
import uuid
import zipfile
from datetime import date, timedelta

import httpx
from dishka import AsyncContainer

from skillproof.application.dto.agents import AgentEvent, AgentRunState
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.sandbox import SandboxProvider
from skillproof.application.interfaces.tasks import PROCESS_AGENT_REQUEST, RUN_PIPELINE, START_REVIEW, TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.pipeline.runner import PipelineService
from skillproof.application.reviews.review import ReviewService
from skillproof.domain.reviews.entities import RunStatus
from skillproof.domain.submissions.entities import SandboxStatus
from tests.api.conftest import login
from tests.api.test_agent_integration import run_tasks
from tests.fakes.adapters import FakeSandboxProvider, RecordingEventPublisher, RecordingTaskQueue, StubAgentClient


def project_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("users-api/docker-compose.yml", "services:\n  api:\n    build: .\n")
        zf.writestr("users-api/Dockerfile", "FROM python:3.12-alpine\n")
        zf.writestr("users-api/app/server.py", "print('synthetic')\n")
    return buf.getvalue()


async def submitted_archive(client: httpx.AsyncClient, container: AsyncContainer, title: str) -> tuple[str, str]:
    """A published ZIP assignment and a reviewed attempt of s1. Returns (assignment_id, submission_id)."""
    t1, s1 = await login(client, "t1"), await login(client, "s1")
    load = (await client.get("/api/teacher/teaching-load", headers=t1)).json()
    discipline = load["disciplines"][0]
    created = await client.post(
        "/api/teacher/assignments",
        headers=t1,
        json={
            "title": title,
            "discipline_id": discipline["id"],
            "group_id": discipline["groups"][0]["id"],
            "deadline_date": (date.today() + timedelta(days=7)).isoformat(),
            "submission_format": "archive",
        },
    )
    aid = str(created.json()["assignment_id"])
    req = await client.post(f"/api/teacher/assignments/{aid}/draft/requirements", headers=t1, json={"text": "201"})
    assert req.status_code == 201
    assert (await client.post(f"/api/teacher/assignments/{aid}/publish", headers=t1)).status_code == 200
    upload = await client.post(
        "/api/files",
        headers=s1,
        data={"kind": "project_archive"},
        files={"file": ("users-api.zip", project_zip(), "application/zip")},
    )
    assert upload.status_code == 201, upload.text
    submitted = await client.post(
        f"/api/student/assignments/{aid}/submissions", headers=s1, json={"file_id": upload.json()["id"]}
    )
    assert submitted.status_code == 201, submitted.text
    queue = await container.get(TaskQueue)
    assert isinstance(queue, RecordingTaskQueue)
    pending = [kwargs for task, kwargs in queue.tasks if task == RUN_PIPELINE]
    queue.tasks = [(task, kwargs) for task, kwargs in queue.tasks if task != RUN_PIPELINE]
    for kwargs in pending:
        async with container() as request:
            await (await request.get(PipelineService)).run(uuid.UUID(kwargs["attempt_id"]), uuid.UUID(kwargs["run_id"]))
    stub = await container.get(AgentClient)
    assert isinstance(stub, StubAgentClient)
    stub.review_result = AgentRunState(run_id="", status=RunStatus.COMPLETED, result={"teacher": {}, "student": {}})
    await run_tasks(container, START_REVIEW)
    async with container() as request:
        await (await request.get(ReviewService)).poll()
    stub.review_result = None
    rows = (await client.get(f"/api/teacher/assignments/{aid}/submissions", headers=t1)).json()
    return aid, next(str(r["submission_id"]) for r in rows["items"] if r.get("submission_id"))


async def test_chat_hands_stopped_sandbox_and_agent_launches_selected_version(
    client: httpx.AsyncClient, container: AsyncContainer
) -> None:
    provider = await container.get(SandboxProvider)
    stub = await container.get(AgentClient)
    publisher = await container.get(EventPublisher)
    assert isinstance(provider, FakeSandboxProvider)
    assert isinstance(stub, StubAgentClient)
    assert isinstance(publisher, RecordingEventPublisher)
    _, sid = await submitted_archive(client, container, "Chat launch")
    _, other_sid = await submitted_archive(client, container, "Chat launch, other attempt")
    t1 = await login(client, "t1")
    detail = (await client.get(f"/api/teacher/submissions/{sid}", headers=t1)).json()
    attempt_id = uuid.UUID(detail["attempt"]["id"])
    archive_sha = detail["attempt"]["archive"]["sha256"]
    async with container() as request:
        uow = await request.get(UnitOfWork)
        deployed = await uow.sandboxes.latest_for_attempt(attempt_id)
        assert deployed is not None
        assert deployed.status is SandboxStatus.DEPLOYED
        assert deployed.external_ref
    # The environment of the selected attempt died (expired, removed): the agent's action is really needed.
    provider.dead.add(deployed.external_ref)
    created_before = len(provider.created)

    stub.script = [
        AgentEvent("run_started", {"run_id": "r-1"}),
        AgentEvent("run_finished", {"status": "completed"}),
    ]
    sent = await client.post(
        f"/api/teacher/submissions/{sid}/chat/messages",
        headers=t1,
        json={"text": "Запусти выбранную работу на сервере", "client_message_id": str(uuid.uuid4())},
    )
    assert sent.status_code == 202, sent.text
    await run_tasks(container, PROCESS_AGENT_REQUEST)
    stub.script = None
    chat_input = stub.submission_inputs[-1]
    assert chat_input.sandbox is not None
    # The backend reported the state and launched nothing itself.
    assert chat_input.sandbox.status == "stopped"
    assert len(provider.created) == created_before
    assert chat_input.sandbox.gateway_url.endswith(f"/{deployed.id}")
    token = {"authorization": f"Bearer {chat_input.sandbox.token}"}
    async with container() as request:
        uow = await request.get(UnitOfWork)
        stopped = await uow.sandboxes.get(deployed.id)
        assert stopped is not None
        assert stopped.status is SandboxStatus.STOPPED
    # Other tools on the stopped sandbox: 410, the agent has to launch it first.
    gone = await client.post(f"/internal/sandboxes/{deployed.id}/files/list", headers=token, json={"path": "."})
    assert gone.status_code == 410

    publisher.events.clear()
    launched = await client.post(
        f"/internal/sandboxes/{deployed.id}/deploy", headers={**token, "X-Agent-Run-ID": "r-1"}
    )
    assert launched.status_code == 200, launched.text
    report = launched.json()
    assert report["status"] == "deployed"
    assert report["attempt_id"] == str(attempt_id)
    assert report["sandbox_id"] == str(deployed.id)
    assert report["version"] == f"archive sha256 {archive_sha}"
    assert report["services"] == ["api"]
    assert len(provider.created) == created_before + 1
    assert provider.created[-1].attempt_id == attempt_id
    assert provider.created[-1].sandbox_id == deployed.id
    chat_events = [d["status"] for ch, e, d in publisher.events if e == "sandbox.status" and ch.startswith("chat:")]
    assert chat_events == ["provisioning", "deploying", "ready"]
    async with container() as request:
        uow = await request.get(UnitOfWork)
        running = await uow.sandboxes.get(deployed.id)
        assert running is not None
        assert running.status is SandboxStatus.DEPLOYED
    listed = await client.post(f"/internal/sandboxes/{deployed.id}/files/list", headers=token, json={"path": "."})
    assert listed.status_code == 200, listed.text

    # The chat token opens only the selected attempt's sandbox.
    other = (await client.get(f"/api/teacher/submissions/{other_sid}", headers=t1)).json()
    async with container() as request:
        uow = await request.get(UnitOfWork)
        other_box = await uow.sandboxes.latest_for_attempt(uuid.UUID(other["attempt"]["id"]))
    assert other_box is not None
    foreign = await client.post(f"/internal/sandboxes/{other_box.id}/deploy", headers=token)
    assert foreign.status_code == 401
    assert len(provider.created) == created_before + 1


async def test_failed_launch_is_a_result_with_log_not_a_crash(
    client: httpx.AsyncClient, container: AsyncContainer
) -> None:
    provider = await container.get(SandboxProvider)
    stub = await container.get(AgentClient)
    assert isinstance(provider, FakeSandboxProvider)
    assert isinstance(stub, StubAgentClient)
    _, sid = await submitted_archive(client, container, "Chat launch failure")
    t1 = await login(client, "t1")
    stub.script = [AgentEvent("run_started", {"run_id": "r-2"}), AgentEvent("run_finished", {"status": "completed"})]
    sent = await client.post(
        f"/api/teacher/submissions/{sid}/chat/messages",
        headers=t1,
        json={"text": "Покажи код", "client_message_id": str(uuid.uuid4())},
    )
    assert sent.status_code == 202
    await run_tasks(container, PROCESS_AGENT_REQUEST)
    stub.script = None
    access = stub.submission_inputs[-1].sandbox
    assert access is not None
    assert access.status == "running"
    sandbox_id = access.gateway_url.rsplit("/", 1)[-1]
    provider.fail_build = True
    try:
        launched = await client.post(
            f"/internal/sandboxes/{sandbox_id}/deploy", headers={"authorization": f"Bearer {access.token}"}
        )
    finally:
        provider.fail_build = False
    assert launched.status_code == 200, launched.text
    report = launched.json()
    assert report["status"] == "failed"
    assert "docker compose build" in report["log_tail"]
    detail = (await client.get(f"/api/teacher/submissions/{sid}", headers=t1)).json()
    assert detail["sandbox_status"] == "failed"
    # A failed launch is not a verdict on the work: requirement results stay as they were.
    assert all(r["status"] != "failed" for r in detail["requirements"])
