"""AI-generation probability end to end through the API (spec 04): states, sorting, access, retries,
stale writes and redelivery. The detector is a fake with controlled outputs; the database is real."""

import hashlib
import io
import json
import uuid
import zipfile
from collections.abc import AsyncIterator
from datetime import date, timedelta
from typing import Any

import httpx
import pytest
from dishka import AsyncContainer

from skillproof.application.detection.service import AiDetectionScheduler, AiDetectionService, fingerprint
from skillproof.application.dto.agents import DocumentInspection
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.detector import DetectorClient, DetectorError
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.security import PasswordHasher
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.tasks import DETECT_AI_GENERATION, TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.config import Settings
from skillproof.domain.common.files import FileKind, StoredFile
from skillproof.domain.detection.entities import AiDetectionStatus
from skillproof.domain.identity.entities import Role, User
from tests.api.conftest import PASSWORD, login
from tests.fakes.adapters import FakeDetectorClient, RecordingEventPublisher, RecordingTaskQueue, StubAgentClient

RUSSIAN_REPORT = (
    "Отчёт по лабораторной работе номер три. В работе я реализовал сортировку слиянием и сравнил её "
    "с быстрой сортировкой на случайных массивах. Получилось, что на больших данных обе работают похоже, "
    "а на почти упорядоченных массивах сортировка слиянием стабильнее. Выводы приведены в конце отчёта."
)


@pytest.fixture
async def detector(container: AsyncContainer) -> AsyncIterator[FakeDetectorClient]:
    fake = await container.get(DetectorClient)
    assert isinstance(fake, FakeDetectorClient)
    fake.reset()
    yield fake
    fake.reset()


async def stub_agents(container: AsyncContainer) -> StubAgentClient:
    agents = await container.get(AgentClient)
    assert isinstance(agents, StubAgentClient)
    return agents


async def queue(container: AsyncContainer) -> RecordingTaskQueue:
    tasks = await container.get(TaskQueue)
    assert isinstance(tasks, RecordingTaskQueue)
    return tasks


async def publisher(container: AsyncContainer) -> RecordingEventPublisher:
    events = await container.get(EventPublisher)
    assert isinstance(events, RecordingEventPublisher)
    return events


async def run(container: AsyncContainer, attempt_id: str) -> AiDetectionStatus | None:
    async with container() as request:
        service = await request.get(AiDetectionService)
        return await service.run(uuid.UUID(attempt_id))


async def make_due(container: AsyncContainer, attempt_id: str) -> None:
    async with container() as request:
        uow = await request.get(UnitOfWork)
        detection = await uow.ai_detections.get_for_attempt(uuid.UUID(attempt_id), lock=True)
        assert detection is not None
        assert detection.next_attempt_at is not None
        detection.next_attempt_at -= timedelta(hours=1)
        await uow.commit()


async def add_student(container: AsyncContainer, login_name: str, like: str) -> None:
    async with container() as request:
        uow = await request.get(UnitOfWork)
        hasher = await request.get(PasswordHasher)
        template = await uow.users.get_by_login(like)
        assert template is not None
        if await uow.users.get_by_login(login_name) is None:
            uow.users.add(
                User(
                    login=login_name,
                    password_hash=hasher.hash(PASSWORD),
                    full_name=login_name,
                    short_name=login_name,
                    role=Role.STUDENT,
                    group_id=template.group_id,
                )
            )
            await uow.commit()


async def create_assignment(
    client: httpx.AsyncClient, headers: dict[str, str], title: str, fmt: str, template_file_id: str | None = None
) -> str:
    load = (await client.get("/api/teacher/teaching-load", headers=headers)).json()
    discipline = load["disciplines"][0]
    body: dict[str, Any] = {
        "title": title,
        "discipline_id": discipline["id"],
        "group_id": discipline["groups"][0]["id"],
        "deadline_date": (date.today() + timedelta(days=7)).isoformat(),
        "submission_format": fmt,
    }
    if template_file_id:
        body["template_file_id"] = template_file_id
    created = await client.post("/api/teacher/assignments", headers=headers, json=body)
    assert created.status_code == 201, created.text
    aid = str(created.json()["assignment_id"])
    req = await client.post(f"/api/teacher/assignments/{aid}/draft/requirements", headers=headers, json={"text": "R"})
    assert req.status_code == 201, req.text
    assert (await client.post(f"/api/teacher/assignments/{aid}/publish", headers=headers)).status_code == 200
    return aid


async def submit_text(
    client: httpx.AsyncClient, container: AsyncContainer, name: str, aid: str, text: str, **inspect: Any
) -> tuple[str, str]:
    """Upload and submit a TXT report as ``name``; the stub parser returns ``text`` for it."""
    headers = await login(client, name)
    data = f"{text}\n{uuid.uuid4()}".encode()
    agents = await stub_agents(container)
    agents.documents[hashlib.sha256(data).hexdigest()] = DocumentInspection(page_count=1, text=text, **inspect)
    upload = await client.post(
        "/api/files", headers=headers, data={"kind": "submission"}, files={"file": ("work.txt", data, "text/plain")}
    )
    assert upload.status_code == 201, upload.text
    submitted = await client.post(
        f"/api/student/assignments/{aid}/submissions", headers=headers, json={"file_id": upload.json()["id"]}
    )
    assert submitted.status_code == 201, submitted.text
    sid = await submission_of(client, aid, name)
    return sid, await current_attempt(client, sid)


async def submission_of(client: httpx.AsyncClient, aid: str, name: str) -> str:
    t1 = await login(client, "t1")
    rows = (await client.get(f"/api/teacher/assignments/{aid}/submissions", headers=t1)).json()["items"]
    return str(next(r["submission_id"] for r in rows if r["student"]["full_name"] == name))


async def current_attempt(client: httpx.AsyncClient, sid: str) -> str:
    t1 = await login(client, "t1")
    return str((await client.get(f"/api/teacher/submissions/{sid}", headers=t1)).json()["attempt"]["id"])


def make_zip(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return out.getvalue()


async def save_snapshot(container: AsyncContainer, attempt_id: str, files: dict[str, str], commit: str) -> None:
    """What the pipeline's clone stage does: store ``git archive`` and the commit, then queue detection."""
    data = make_zip(files)
    async with container() as request:
        uow = await request.get(UnitOfWork)
        storage = await request.get(FileStorage)
        settings = await request.get(Settings)
        attempt = await uow.attempts.get(uuid.UUID(attempt_id))
        assert attempt is not None
        stored = StoredFile(
            bucket=settings.s3_bucket_submissions,
            object_key=f"archives/{attempt.id}/{commit}.zip",
            original_name="repo.zip",
            content_type="application/zip",
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            kind=FileKind.SUBMISSION_ARCHIVE,
            uploaded_by=None,
        )
        await storage.put(stored.bucket, stored.object_key, data, stored.content_type)
        uow.files.add(stored)
        await uow.flush()
        attempt.archive_file_id = stored.id
        attempt.commit_sha = commit
        await uow.commit()
        submission = await uow.submissions.get(attempt.submission_id)
        assert submission is not None
        await (await request.get(AiDetectionScheduler)).snapshot_saved(attempt, submission)


async def card(client: httpx.AsyncClient, sid: str, headers: dict[str, str]) -> dict[str, Any]:
    response = await client.get(f"/api/teacher/submissions/{sid}", headers=headers)
    assert response.status_code == 200, response.text
    return dict(response.json())


async def row(client: httpx.AsyncClient, aid: str, sid: str, headers: dict[str, str]) -> dict[str, Any]:
    rows = (await client.get(f"/api/teacher/assignments/{aid}/submissions", headers=headers)).json()["items"]
    return dict(next(r for r in rows if r["submission_id"] == sid))


# --- documents ---------------------------------------------------------------------------------


async def test_document_gets_percent_in_row_and_card(
    client: httpx.AsyncClient, container: AsyncContainer, detector: FakeDetectorClient
) -> None:
    t1, _s1 = await login(client, "t1"), await login(client, "s1")
    aid = await create_assignment(client, t1, "AI text", "file")
    tasks = await queue(container)
    tasks.tasks.clear()
    sid, attempt_id = await submit_text(client, container, "s1", aid, RUSSIAN_REPORT)
    assert (DETECT_AI_GENERATION, {"attempt_id": attempt_id}) in tasks.tasks

    pending = await card(client, sid, t1)
    assert pending["metrics"]["ai_generation_percent"] is None
    assert pending["metrics"]["ai_generation_status"] == "pending"

    detector.probability = 0.734
    events = await publisher(container)
    events.events.clear()
    assert await run(container, attempt_id) is AiDetectionStatus.DONE

    body = await card(client, sid, t1)
    assert body["metrics"]["ai_generation_percent"] == 73
    assert body["metrics"]["ai_generation_status"] == "done"
    info = body["ai_detection"]
    assert info["kind"] == "text"
    assert info["percent"] == 73
    assert info["probability"] == pytest.approx(0.734)
    assert info["model_id"] == FakeDetectorClient.MODEL
    assert info["model_revision"] == FakeDetectorClient.REVISION
    assert info["algorithm_version"] == "skillproof-text-prep-2+fake-agg-1"
    assert info["coverage"]["text"]["sent_chars"] == len(RUSSIAN_REPORT)
    assert info["coverage"]["text"]["processed_share"] == 1
    assert info["checked_at"] is not None
    assert (await row(client, aid, sid, t1))["ai_generation_percent"] == 73

    # The detector got exactly the stored input; its fingerprint is on the card.
    prepared = (await client.get(f"/api/teacher/submissions/{sid}/ai-detection/input", headers=t1)).json()
    assert prepared["payload"] == {"kind": "text", "text": RUSSIAN_REPORT}
    assert prepared["fingerprint"] == fingerprint(prepared["payload"]) == info["input_fingerprint"]
    assert detector.calls == [("text", RUSSIAN_REPORT)]

    # Teacher-only signals: the submission channel event is filtered by role, the row is refreshed.
    updated = [(c, d) for c, e, d in events.events if e == "ai_detection.updated"]
    assert updated
    assert all(d["_audience"] == "teacher" for _, d in updated)
    assert any(e == "submission.updated" and c == f"assignment:{aid}" for c, e, _ in events.events)


async def test_truncated_document_is_partial_and_states_without_material(
    client: httpx.AsyncClient, container: AsyncContainer, detector: FakeDetectorClient
) -> None:
    t1 = await login(client, "t1")
    for name in ("ai_doc_a", "ai_doc_b", "ai_doc_c"):
        await add_student(container, name, like="s1")
    aid = await create_assignment(client, t1, "AI text states", "file")

    sid, attempt_id = await submit_text(client, container, "ai_doc_a", aid, RUSSIAN_REPORT, text_truncated=True)
    detector.text_truncated = True
    assert await run(container, attempt_id) is AiDetectionStatus.PARTIAL
    info = (await card(client, sid, t1))["ai_detection"]
    assert info["percent"] == 50
    assert "полный объём документа неизвестен" in info["reason"]
    assert info["coverage"]["text"]["source_truncated"] is True
    assert info["coverage"]["text"]["model_truncated"] is True

    sid, attempt_id = await submit_text(client, container, "ai_doc_b", aid, "")
    assert await run(container, attempt_id) is AiDetectionStatus.INSUFFICIENT_DATA
    info = (await card(client, sid, t1))["ai_detection"]
    assert (info["percent"], info["status"]) == (None, "insufficient_data")
    assert "скан" in info["reason"]

    english = "This laboratory report describes merge sort and quick sort experiments in detail. " * 4
    sid, attempt_id = await submit_text(client, container, "ai_doc_c", aid, english)
    assert await run(container, attempt_id) is AiDetectionStatus.UNSUPPORTED_LANGUAGE
    assert (await row(client, aid, sid, t1))["ai_generation_status"] == "unsupported_language"
    assert len(detector.calls) == 1  # nothing was sent for the empty and the English document


# --- GitHub ------------------------------------------------------------------------------------


async def test_github_snapshot_with_template_and_stale_write(
    client: httpx.AsyncClient, container: AsyncContainer, detector: FakeDetectorClient
) -> None:
    t1 = await login(client, "t1")
    await add_student(container, "ai_git", like="s1")
    student = await login(client, "ai_git")
    template = make_zip({"main.py": "def solve():\n    pass\n", "README.md": "# Задание\n"})
    upload = await client.post(
        "/api/files", headers=t1, data={"kind": "template"}, files={"file": ("t.zip", template, "application/zip")}
    )
    assert upload.status_code == 201, upload.text
    aid = await create_assignment(client, t1, "AI github", "github", template_file_id=upload.json()["id"])
    submitted = await client.post(
        f"/api/student/assignments/{aid}/submissions", headers=student, json={"repo_url": "https://github.com/x/y"}
    )
    assert submitted.status_code in (200, 201), submitted.text
    sid = await submission_of(client, aid, "ai_git")
    attempt_id = await current_attempt(client, sid)

    # Before the snapshot exists: «Проверяем», the task has nothing to do.
    assert (await card(client, sid, t1))["ai_detection"]["status"] == "pending"
    assert await run(container, attempt_id) is None

    first = {"main.py": "def solve():\n    return 42\n", "web/app.js": "let a = 1;\n", "README.md": "# Мой\n"}
    await save_snapshot(container, attempt_id, first, "a" * 40)
    second = {"main.py": "def solve():\n    return 7\n"}

    async def redeploy() -> None:  # a new snapshot lands while the first calculation is in the detector
        await save_snapshot(container, attempt_id, second, "b" * 40)

    detector.during = redeploy
    detector.probability = 0.9
    assert await run(container, attempt_id) is None  # the stale result was dropped
    assert (await card(client, sid, t1))["metrics"]["ai_generation_percent"] is None

    detector.probability = 0.2
    assert await run(container, attempt_id) is AiDetectionStatus.DONE
    info = (await card(client, sid, t1))["ai_detection"]
    assert (info["percent"], info["commit_sha"], info["kind"]) == (20, "b" * 40, "code")
    assert info["coverage"]["code"]["files_checked"] == 1
    assert info["coverage"]["code"]["languages"] == [{"language": "python", "files": 1}]
    assert info["coverage"]["code"]["template_applied"] is True
    prepared = (await client.get(f"/api/teacher/submissions/{sid}/ai-detection/input", headers=t1)).json()
    # Only the line changed against the template of this assignment version is sent.
    assert prepared["payload"]["files"] == [{"path": "main.py", "language": "python", "content": "    return 7"}]

    # Redelivery of the same task: no second call, no duplicate, same result.
    calls = len(detector.calls)
    assert await run(container, attempt_id) is None
    assert len(detector.calls) == calls
    async with container() as request:
        uow = await request.get(UnitOfWork)
        detection = await uow.ai_detections.get_for_attempt(uuid.UUID(attempt_id))
        assert detection is not None
        assert detection.percent == 20

    # The first snapshot with JavaScript would have been partial: check the rule through a re-run on it.
    await save_snapshot(container, attempt_id, first, "a" * 40)
    detector.probability = 0.5
    assert await run(container, attempt_id) is AiDetectionStatus.PARTIAL
    info = (await card(client, sid, t1))["ai_detection"]
    assert info["percent"] == 50
    assert info["coverage"]["code"]["unsupported_languages"] == ["JavaScript (1)"]
    assert "неподдерживаемых языках" in info["reason"]


async def test_zip_from_disk_is_not_checked(client: httpx.AsyncClient, container: AsyncContainer) -> None:
    t1 = await login(client, "t1")
    await add_student(container, "ai_zip", like="s1")
    student = await login(client, "ai_zip")
    aid = await create_assignment(client, t1, "AI zip", "archive")
    data = make_zip({"main.py": "print(1)\n", "docker-compose.yml": "services: {}\n"})
    upload = await client.post(
        "/api/files",
        headers=student,
        data={"kind": "project_archive"},
        files={"file": ("p.zip", data, "application/zip")},
    )
    assert upload.status_code == 201, upload.text
    submitted = await client.post(
        f"/api/student/assignments/{aid}/submissions", headers=student, json={"file_id": upload.json()["id"]}
    )
    assert submitted.status_code in (200, 201), submitted.text
    sid = await submission_of(client, aid, "ai_zip")
    info = (await card(client, sid, t1))["ai_detection"]
    assert (info["status"], info["percent"], info["kind"], info["can_rerun"]) == ("not_applicable", None, None, False)
    rerun = await client.post(f"/api/teacher/submissions/{sid}/ai-detection/rerun", headers=t1)
    assert rerun.status_code == 409
    assert rerun.json()["code"] == "ai_detection.not_applicable"


# --- retries, re-run, resubmission ----------------------------------------------------------------


async def test_retries_then_failed_then_teacher_rerun(
    client: httpx.AsyncClient, container: AsyncContainer, detector: FakeDetectorClient
) -> None:
    t1 = await login(client, "t1")
    await add_student(container, "ai_retry", like="s1")
    aid = await create_assignment(client, t1, "AI retries", "file")
    sid, attempt_id = await submit_text(client, container, "ai_retry", aid, RUSSIAN_REPORT)
    settings = await container.get(Settings)

    detector.errors = [
        DetectorError("model_unavailable", retryable=True) for _ in range(settings.ai_detection_max_attempts)
    ]
    assert await run(container, attempt_id) is AiDetectionStatus.PENDING
    info = (await card(client, sid, t1))["ai_detection"]
    assert (info["status"], info["percent"], info["attempts"]) == ("pending", None, 1)
    assert await run(container, attempt_id) is None  # backoff: not due yet

    async with container() as request:
        sweeper = await request.get(AiDetectionService)
        tasks = await queue(container)
        tasks.tasks.clear()
        await sweeper.sweep()
        assert (DETECT_AI_GENERATION, {"attempt_id": attempt_id}) not in tasks.tasks  # backoff not over
    for _ in range(settings.ai_detection_max_attempts - 1):
        await make_due(container, attempt_id)
        async with container() as request:
            assert await (await request.get(AiDetectionService)).sweep() >= 1
        assert (DETECT_AI_GENERATION, {"attempt_id": attempt_id}) in tasks.tasks
        await run(container, attempt_id)
    info = (await card(client, sid, t1))["ai_detection"]
    assert (info["status"], info["percent"], info["can_rerun"]) == ("failed", None, True)
    assert info["reason"] == "Модель детектора ещё загружается или недоступна"
    assert (await row(client, aid, sid, t1))["ai_generation_status"] == "failed"

    # The model is back: the teacher re-runs on the saved input, twice in a row (idempotent).
    first = await client.post(f"/api/teacher/submissions/{sid}/ai-detection/rerun", headers=t1)
    second = await client.post(f"/api/teacher/submissions/{sid}/ai-detection/rerun", headers=t1)
    assert first.status_code == second.status_code == 202
    assert first.json()["status"] == second.json()["status"] == "pending"
    detector.probability = 1.0
    assert await run(container, attempt_id) is AiDetectionStatus.DONE
    assert await run(container, attempt_id) is None
    info = (await card(client, sid, t1))["ai_detection"]
    assert (info["status"], info["percent"], info["attempts"]) == ("done", 100, 1)
    async with container() as request:
        uow = await request.get(UnitOfWork)
        detection = await uow.ai_detections.get_for_attempt(uuid.UUID(attempt_id))
        assert detection is not None
        assert detection.generation == 1


async def test_invalid_probability_is_a_visible_failure_not_a_number(
    client: httpx.AsyncClient, container: AsyncContainer, detector: FakeDetectorClient
) -> None:
    t1 = await login(client, "t1")
    await add_student(container, "ai_nan", like="s1")
    aid = await create_assignment(client, t1, "AI invalid", "file")
    sid, attempt_id = await submit_text(client, container, "ai_nan", aid, RUSSIAN_REPORT)
    detector.probability = float("nan")
    assert await run(container, attempt_id) is AiDetectionStatus.FAILED
    info = (await card(client, sid, t1))["ai_detection"]
    assert (info["percent"], info["probability"]) == (None, None)
    assert info["reason"] == "Детектор вернул вероятность вне диапазона 0–1"


async def test_resubmission_hides_the_old_percent_at_once(
    client: httpx.AsyncClient, container: AsyncContainer, detector: FakeDetectorClient
) -> None:
    t1 = await login(client, "t1")
    await add_student(container, "ai_resubmit", like="s1")
    aid = await create_assignment(client, t1, "AI resubmit", "file")
    sid, first_attempt = await submit_text(client, container, "ai_resubmit", aid, RUSSIAN_REPORT)
    detector.probability = 0.8
    assert await run(container, first_attempt) is AiDetectionStatus.DONE
    assert (await row(client, aid, sid, t1))["ai_generation_percent"] == 80

    # Second attempt while a calculation for it has not started; then the first one is still queued again.
    _, second_attempt = await submit_text(client, container, "ai_resubmit", aid, RUSSIAN_REPORT + " Дополнение.")
    assert second_attempt != first_attempt
    current = await row(client, aid, sid, t1)
    assert (current["ai_generation_percent"], current["ai_generation_status"]) == (None, "pending")
    assert (await card(client, sid, t1))["metrics"]["ai_generation_percent"] is None

    detector.probability = 0.1
    assert await run(container, second_attempt) is AiDetectionStatus.DONE
    assert (await row(client, aid, sid, t1))["ai_generation_percent"] == 10


# --- sorting and access ------------------------------------------------------------------------


async def test_sorting_by_ai_generation_is_numeric_with_nulls_last(
    client: httpx.AsyncClient, container: AsyncContainer, detector: FakeDetectorClient
) -> None:
    t1 = await login(client, "t1")
    names = ("ai_sort_zero", "ai_sort_hundred", "ai_sort_seven", "ai_sort_pending")
    for name in names:
        await add_student(container, name, like="s1")
    aid = await create_assignment(client, t1, "AI sort", "file")
    sids: dict[str, str] = {}
    for name, probability in zip(names, (0.0, 1.0, 0.07, None), strict=True):
        sid, attempt_id = await submit_text(client, container, name, aid, RUSSIAN_REPORT)
        sids[name] = sid
        if probability is not None:
            detector.probability = probability
            assert await run(container, attempt_id) is AiDetectionStatus.DONE

    async def order(direction: str) -> list[int | None]:
        url = f"/api/teacher/assignments/{aid}/submissions?sort=ai_generation&order={direction}"
        rows = (await client.get(url, headers=t1)).json()["items"]
        return [r["ai_generation_percent"] for r in rows]

    asc, desc = await order("asc"), await order("desc")
    assert asc[:3] == [0, 7, 100]
    assert desc[:3] == [100, 7, 0]
    assert all(value is None for value in asc[3:])
    assert all(value is None for value in desc[3:])
    assert len(asc) > 4  # unsubmitted students of the group are there too, after the numbers


async def test_student_and_other_teacher_get_nothing(
    client: httpx.AsyncClient, container: AsyncContainer, detector: FakeDetectorClient
) -> None:
    t1, t2 = await login(client, "t1"), await login(client, "t2")
    await add_student(container, "ai_access", like="s1")
    student = await login(client, "ai_access")
    aid = await create_assignment(client, t1, "AI access", "file")
    sid, attempt_id = await submit_text(client, container, "ai_access", aid, RUSSIAN_REPORT)
    detector.probability = 0.42
    assert await run(container, attempt_id) is AiDetectionStatus.DONE

    for headers, expected in ((student, 403), (t2, 404)):
        for method, path in (
            ("GET", f"/api/teacher/submissions/{sid}"),
            ("GET", f"/api/teacher/submissions/{sid}/ai-detection/input"),
            ("POST", f"/api/teacher/submissions/{sid}/ai-detection/rerun"),
        ):
            response = await client.request(method, path, headers=headers)
            assert response.status_code == expected, (method, path, response.text)
        assert (await client.get(f"/api/teacher/assignments/{aid}/submissions", headers=headers)).status_code in (
            403,
            404,
        )

    student_views = [
        await client.get(f"/api/student/assignments/{aid}", headers=student),
        await client.get(f"/api/student/assignments/{aid}/submission", headers=student),
    ]
    for response in student_views:
        assert response.status_code == 200, response.text
        dumped = json.dumps(response.json())
        assert "ai_" not in dumped
        assert "probability" not in dumped
    events = await publisher(container)
    for channel, event, data in events.events:
        if event == "ai_detection.updated" or channel.startswith("assignment:"):
            assert data.get("_audience") == "teacher", (channel, event)
