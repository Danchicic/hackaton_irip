"""Backend ↔ agents on recorded data: SSE streams captured from the real agent service (LLM_PROVIDER=fake),
review completion and chat sessions the agent service does not know."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from dishka import AsyncContainer

from skillproof.application.agents.processor import AgentRequestProcessor
from skillproof.application.dto.agents import (
    AgentEvent,
    AgentRunState,
    AssignmentChatInput,
    DraftSnapshot,
    PreferenceConfirmationData,
    PreferenceData,
)
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.tasks import PROCESS_AGENT_REQUEST, START_REVIEW, SYNC_MEMORY_RULES, TaskQueue
from skillproof.application.memory.profile import ProfileService
from skillproof.application.reviews.review import ReviewService
from skillproof.config import Settings
from skillproof.domain.reviews.entities import RunStatus
from skillproof.infrastructure.agents.http_client import HttpAgentClient
from tests.api.conftest import login
from tests.fakes.adapters import RecordingEventPublisher, RecordingTaskQueue, StubAgentClient

DATA = Path(__file__).parent.parent / "data" / "agents"
# Requirement ids sent to the agent service when the streams were recorded.
RECORDED_FIRST = "00000000-0000-4000-8000-0000000000aa"
RECORDED_SECOND = "00000000-0000-4000-8000-0000000000bb"


@pytest.fixture
async def stub(container: AsyncContainer) -> AsyncIterator[StubAgentClient]:
    agents = await container.get(AgentClient)
    assert isinstance(agents, StubAgentClient)
    yield agents
    agents.script, agents.review_result = None, None


async def recorded_events(container: AsyncContainer, name: str, ids: dict[str, str]) -> list[AgentEvent]:
    """Parse a recorded stream with the real HTTP client, substituting the requirement ids."""
    body = (DATA / name).read_text(encoding="utf-8")
    for recorded, actual in ids.items():
        body = body.replace(recorded, actual)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})

    settings = await container.get(Settings)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = HttpAgentClient(http, settings)
        payload = AssignmentChatInput(
            teacher_id=uuid.uuid4(),
            discipline_id=uuid.uuid4(),
            assignment_version_id=uuid.uuid4(),
            text="",
            submission_format="file",
            use_methodology=False,
            use_memory=False,
            draft=DraftSnapshot(requirements=[], questions=[]),
            methodology=None,
        )
        return [event async for event in client.stream_assignment_message(str(uuid.uuid4()), payload, "k")]


async def run_tasks(container: AsyncContainer, name: str) -> None:
    queue = await container.get(TaskQueue)
    assert isinstance(queue, RecordingTaskQueue)
    pending = [kwargs for task, kwargs in queue.tasks if task == name]
    queue.tasks = [(task, kwargs) for task, kwargs in queue.tasks if task != name]
    for kwargs in pending:
        async with container() as request:
            if name == PROCESS_AGENT_REQUEST:
                processor = await request.get(AgentRequestProcessor)
                await processor.process(uuid.UUID(kwargs["request_id"]))
            else:
                review = await request.get(ReviewService)
                await review.start(uuid.UUID(kwargs["attempt_id"]))


async def events(container: AsyncContainer) -> RecordingEventPublisher:
    publisher = await container.get(EventPublisher)
    assert isinstance(publisher, RecordingEventPublisher)
    return publisher


async def create_assignment(client: httpx.AsyncClient, headers: dict[str, str], title: str) -> str:
    load = (await client.get("/api/teacher/teaching-load", headers=headers)).json()
    discipline = load["disciplines"][0]
    created = await client.post(
        "/api/teacher/assignments",
        headers=headers,
        json={
            "title": title,
            "discipline_id": discipline["id"],
            "group_id": discipline["groups"][0]["id"],
            "deadline_date": (date.today() + timedelta(days=7)).isoformat(),
            "submission_format": "file",
        },
    )
    assert created.status_code == 201, created.text
    return str(created.json()["assignment_id"])


async def test_recorded_draft_operations_are_applied(
    client: httpx.AsyncClient, container: AsyncContainer, stub: StubAgentClient
) -> None:
    t1 = await login(client, "t1")
    aid = await create_assignment(client, t1, "Recorded draft ops")
    base = f"/api/teacher/assignments/{aid}/draft"
    first = (await client.post(f"{base}/requirements", headers=t1, json={"text": "Есть README"})).json()["id"]
    second = (await client.post(f"{base}/requirements", headers=t1, json={"text": "Есть тесты"})).json()["id"]
    ids = {RECORDED_FIRST: first, RECORDED_SECOND: second}

    async def send(stream: str, path: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        stub.script = await recorded_events(container, stream, ids)
        response = await client.post(
            f"{base}/{path}", headers=t1, json={**body, "client_message_id": str(uuid.uuid4())}
        )
        assert response.status_code == 202, response.text
        await run_tasks(container, PROCESS_AGENT_REQUEST)
        draft = (await client.get(base, headers=t1)).json()
        return list(draft["requirements"]) + list(draft["questions"])

    chat = {"use_methodology": False, "use_memory": False}
    items = await send("assignment_chat_add.sse", "chat/messages", {"text": "Добавь требование", **chat})
    added = [r for r in items if r["text"] == "Сервис должен возвращать 201 при успешной регистрации"]
    assert len(added) == 1
    assert added[0]["position"] == 3
    assert added[0]["check_hint"] == "HTTP-запрос к приложению: ожидается статус 201"
    assert added[0]["sources"][0]["kind"] == "chat"

    items = await send("assignment_chat_update.sse", "chat/messages", {"text": "Измени пункт 1", **chat})
    assert next(r for r in items if r["id"] == first)["text"] == "README описывает запуск"

    items = await send("assignment_chat_remove.sse", "chat/messages", {"text": "Удали пункт 2", **chat})
    assert second not in {r["id"] for r in items}
    assert [r["position"] for r in items if "position" in r and "kind" not in r] == [1, 2]

    items = await send("assignment_questions_closed.sse", "questions/generate", {"kind": "closed", "count": 2})
    questions = [q for q in items if q.get("kind") == "closed"]
    assert len(questions) == 2
    assert all(q["correct_option"] == 0 and len(q["options"]) == 3 for q in questions)
    assert all(q["reference_answer"] for q in questions)

    updates = [e for _, e, d in (await events(container)).events if e == "draft.updated"]
    assert len(updates) >= 4


async def test_review_completion_marks_attempt_reviewed(
    client: httpx.AsyncClient, container: AsyncContainer, stub: StubAgentClient
) -> None:
    t1, s1 = await login(client, "t1"), await login(client, "s1")
    aid = await create_assignment(client, t1, "Review completion")
    base = f"/api/teacher/assignments/{aid}/draft"
    assert (await client.post(f"{base}/requirements", headers=t1, json={"text": "Есть отчёт"})).status_code == 201
    assert (await client.post(f"/api/teacher/assignments/{aid}/publish", headers=t1)).status_code == 200
    upload = await client.post(
        "/api/files",
        headers=s1,
        data={"kind": "submission"},
        files={"file": ("work.txt", b"synthetic report", "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    submitted = await client.post(
        f"/api/student/assignments/{aid}/submissions", headers=s1, json={"file_id": upload.json()["id"]}
    )
    assert submitted.status_code == 201, submitted.text

    stub.review_result = AgentRunState(
        run_id="", status=RunStatus.COMPLETED, result={"teacher": {"summary": "ok"}, "student": {}}
    )
    await run_tasks(container, START_REVIEW)
    publisher = await events(container)
    publisher.events.clear()
    async with container() as request:
        await (await request.get(ReviewService)).poll()

    sid = (await client.get(f"/api/student/assignments/{aid}/submission", headers=s1)).json()
    status_events = [d for _, e, d in publisher.events if e == "submission.status_changed"]
    assert status_events
    assert status_events[-1]["status"] == "reviewed"
    # Section 4.4: the automatic check is over, the grade is not set yet → «Автопроверка завершена».
    assert sid["status"] == "checked"
    teacher_rows = (await client.get(f"/api/teacher/assignments/{aid}/submissions", headers=t1)).json()
    submission_id = next(r["submission_id"] for r in teacher_rows["items"] if r.get("submission_id"))
    detail = (await client.get(f"/api/teacher/submissions/{submission_id}", headers=t1)).json()
    assert detail["review"]["status"] == "completed"


async def test_unknown_agent_session_is_recreated(
    client: httpx.AsyncClient, container: AsyncContainer, stub: StubAgentClient
) -> None:
    t1 = await login(client, "t1")
    aid = await create_assignment(client, t1, "Stale chat session")
    url = f"/api/teacher/assignments/{aid}/draft/chat/messages"
    history = await client.get(url, headers=t1)
    assert history.status_code == 200, history.text
    chat_id = history.json()["chat_id"]

    stub.sessions.clear()  # the agent service lost every session (demo data from the fake, DB reset)
    history = await client.get(url, headers=t1)
    assert history.status_code == 200, history.text
    assert history.json() == {"chat_id": chat_id, "items": []}
    assert len(stub.sessions) == 1

    stub.sessions.clear()
    stub.script = await recorded_events(container, "assignment_chat_add.sse", {})
    sent = await client.post(
        url,
        headers=t1,
        json={
            "text": "Добавь требование",
            "use_methodology": False,
            "use_memory": False,
            "client_message_id": str(uuid.uuid4()),
        },
    )
    assert sent.status_code == 202, sent.text
    await run_tasks(container, PROCESS_AGENT_REQUEST)
    (session_id, _), *_ = stub.streamed[-1:]
    assert session_id in stub.sessions
    finished = [d for _, e, d in (await events(container)).events if e == "run.finished"]
    assert finished[-1]["status"] == "completed"


async def test_publication_hands_context_to_profile_update_and_teacher_manages_preferences(
    client: httpx.AsyncClient, container: AsyncContainer, stub: StubAgentClient
) -> None:
    t1, t2 = await login(client, "t1"), await login(client, "t2")
    aid = await create_assignment(client, t1, "Profile context")
    base = f"/api/teacher/assignments/{aid}/draft"
    assert (await client.post(f"{base}/requirements", headers=t1, json={"text": "Есть отчёт"})).status_code == 201
    assert (await client.post(f"/api/teacher/assignments/{aid}/publish", headers=t1)).status_code == 200

    queue = await container.get(TaskQueue)
    assert isinstance(queue, RecordingTaskQueue)
    version_id = [kw for task, kw in queue.tasks if task == SYNC_MEMORY_RULES][-1]["version_id"]
    stub.profile_updates.clear()
    for _ in range(2):  # redelivered task: the same idempotency key, so the agents start one run
        async with container() as request:
            await (await request.get(ProfileService)).publish(uuid.UUID(version_id))
    (key, payload), (key2, _) = stub.profile_updates
    assert key == key2 == f"profile:{version_id}"
    assert str(payload.assignment_id) == aid
    assert payload.version_number == 1
    assert [r.text for r in payload.requirements] == ["Есть отчёт"]
    assert [s["kind"] for s in payload.requirements[0].sources] == ["manual"]

    preference = PreferenceData(
        id="p-1",
        scope="general",
        discipline_id=None,
        kind="verification",
        statement="Проверять сохранность состояния после отказа",
        applies_when="Операция может быть отклонена",
        action="Сравнить состояние до и после",
        state="active",
        state_reason=None,
        version=2,
        edited_by_teacher=False,
        confirmations=[
            PreferenceConfirmationData(aid, str(payload.discipline_id), str(payload.version_id), 1, 1),
        ],
        updated_at=datetime.now(UTC),
    )
    stub.preferences["p-1"] = (payload.teacher_id, preference)
    listed = (await client.get("/api/teacher/profile/preferences", headers=t1)).json()["items"]
    assert [p["id"] for p in listed] == ["p-1"]
    assert listed[0]["basis"][0]["assignment_title"] == "Profile context"
    assert (await client.get("/api/teacher/profile/preferences", headers=t2)).json()["items"] == []

    patched = await client.patch(
        "/api/teacher/profile/preferences/p-1", headers=t1, json={"action": "Сравнить список до и после"}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["edited_by_teacher"] is True
    assert patched.json()["version"] == 3
    assert (await client.delete("/api/teacher/profile/preferences/p-1", headers=t2)).status_code == 404
    assert (await client.delete("/api/teacher/profile/preferences/p-1", headers=t1)).status_code == 204
    assert (await client.get("/api/teacher/profile/preferences", headers=t1)).json()["items"] == []
