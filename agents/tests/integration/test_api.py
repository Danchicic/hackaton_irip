"""End-to-end contract checks of docs/agents/prd.md section 8 on the fake model and fake sandbox."""

import hashlib
import json
from typing import Any
from uuid import UUID, uuid4

import httpx
from dishka import AsyncContainer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from skillproof_agents.application.interfaces.journal import ToolJournal
from skillproof_agents.application.interfaces.queue import RunQueue
from skillproof_agents.application.memory.service import MemoryService
from skillproof_agents.application.reviews.processor import ReviewProcessor
from skillproof_agents.config import Settings
from skillproof_agents.domain.tools import ToolCallStatus, ToolEffect
from skillproof_agents.presentation.worker.main import Worker
from tests.integration.conftest import FIXTURES, parse_sse

REQUIREMENTS = [
    {"id": "r1", "text": "Возвращать 201 при регистрации"},
    {"id": "r2", "text": "Возвращать 409 при повторной регистрации"},
    {"id": "r3", "text": "Не возвращать хеш пароля в ответах API"},
]


def document(base_url: str, name: str) -> dict[str, Any]:
    data = (FIXTURES / name).read_bytes()
    return {
        "url": f"{base_url}/{name}",
        "sha256": hashlib.sha256(data).hexdigest(),
        "content_type": "application/pdf",
        "original_name": name,
    }


def review_body(attempt: str, gateway: str = "sb-1") -> dict[str, Any]:
    return {
        "attempt_id": attempt,
        "assignment_version_id": "v-1",
        "submission_format": "github",
        "repo_url": "https://github.com/synthetic/lab3",
        "commit_sha": "abc123",
        "sandbox": {"gateway_url": f"http://api:8000/internal/sandboxes/{gateway}", "token": "sandbox-secret-token"},
        "requirements": REQUIREMENTS,
    }


async def worker(container: AsyncContainer, settings: Settings) -> Worker:
    return Worker(
        queue=await container.get(RunQueue),
        processor=await container.get(ReviewProcessor),
        memory=await container.get(MemoryService),
        settings=settings,
    )


async def test_service_token_and_idempotency_key_are_required(client: httpx.AsyncClient) -> None:
    assert (await client.get("/health")).json()["checks"]["database"] is True
    response = await client.post("/reviews", json=review_body("a"), headers={"Authorization": "Bearer wrong"})
    assert response.status_code == 401
    response = await client.post("/reviews", json=review_body("a"))
    assert response.status_code == 400 and response.json()["code"] == "idempotency_key.required"


async def test_assignment_chat_streams_events_and_replays_by_idempotency_key(
    client: httpx.AsyncClient, file_server: str
) -> None:
    await client.post(
        "/memory/rules",
        json={"teacher_id": "t-1", "discipline_id": "d-1", "text": "Не возвращать хеш пароля в ответах API"},
    )
    session = (
        await client.post(
            "/assignment-chats", json={"teacher_id": "t-1", "discipline_id": "d-1", "assignment_version_ref": "v-1"}
        )
    ).json()
    body = {
        "text": "Собери требования по методичке",
        "draft": {"requirements": [], "questions": []},
        "submission_format": "github",
        "use_methodology": True,
        "use_memory": True,
        "methodology": document(file_server, "lab3_metodichka.pdf"),
    }
    url = f"/assignment-chats/{session['session_id']}/messages"
    first = await client.post(url, json=body, headers={"Idempotency-Key": "chat:1"})
    assert first.status_code == 200 and first.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(first.text)
    names = [name for name, _ in events]
    assert names[0] == "run_started" and names[-1] == "run_finished"
    assert {"step", "draft", "message_delta", "message_completed"} <= set(names)
    draft = next(data for name, data in events if name == "draft")
    kinds = {op["text"]: op["sources"][0]["kind"] for op in draft["requirement_ops"]}
    assert kinds["Не возвращать хеш пароля в ответах API"] == "memory"
    assert kinds["Возвращать 201 при регистрации"] == "methodology"
    run_id = events[0][1]["run_id"]

    replay = parse_sse((await client.post(url, json=body, headers={"Idempotency-Key": "chat:1"})).text)
    assert replay[0][1]["run_id"] == run_id
    history = (await client.get(f"/assignment-chats/{session['session_id']}/messages")).json()["items"]
    assert [m["role"] for m in history] == ["teacher", "assistant"]
    run = (await client.get(f"/runs/{run_id}")).json()
    assert run["status"] == "completed" and run["result"]["message"]["draft"]["kind"] == "assignment"


async def test_review_result_is_split_and_token_is_not_stored(
    client: httpx.AsyncClient, container: AsyncContainer, settings: Settings
) -> None:
    created = await client.post("/reviews", json=review_body("att-1"), headers={"Idempotency-Key": "review:att-1"})
    assert created.status_code == 202
    again = await client.post("/reviews", json=review_body("att-1"), headers={"Idempotency-Key": "review:att-1"})
    assert again.json()["run_id"] == created.json()["run_id"]
    run_id = created.json()["run_id"]

    assert await (await worker(container, settings)).process_next()
    run = (await client.get(f"/runs/{run_id}")).json()
    assert run["status"] == "completed"
    teacher, student = run["result"]["teacher"], run["result"]["student"]
    statuses = {r["requirement_id"]: r["status"] for r in teacher["requirements"]}
    assert statuses == {"r1": "passed", "r2": "passed", "r3": "failed"}
    assert teacher["summary"] and teacher["individual_questions"]
    assert set(student) == {"feedback"}
    dumped = json.dumps(student, ensure_ascii=False)
    assert teacher["summary"] not in dumped
    assert all(q["reference_answer"] not in dumped for q in teacher["individual_questions"])

    factory = await container.get(async_sessionmaker[AsyncSession])
    async with factory() as session:
        stored = await session.execute(text("SELECT input::text FROM agent_runs WHERE id = :id"), {"id": run_id})
        assert "sandbox-secret-token" not in stored.scalar_one()

    more = await client.post(
        f"/reviews/{run_id}/questions/generate", json={"count": 2}, headers={"Idempotency-Key": "more:1"}
    )
    assert more.status_code == 202
    assert await (await worker(container, settings)).process_next()
    extra = (await client.get(f"/runs/{more.json()['run_id']}")).json()
    assert extra["status"] == "completed" and len(extra["result"]["teacher"]["individual_questions"]) == 2


async def test_unavailable_sandbox_gives_partial_not_checked(
    client: httpx.AsyncClient, container: AsyncContainer, settings: Settings
) -> None:
    body = review_body("att-down", gateway="unavailable")
    run_id = (await client.post("/reviews", json=body, headers={"Idempotency-Key": "review:down"})).json()["run_id"]
    assert await (await worker(container, settings)).process_next()
    run = (await client.get(f"/runs/{run_id}")).json()
    assert run["status"] == "partial" and run["partial_reason"]
    assert {r["status"] for r in run["result"]["teacher"]["requirements"]} == {"not_checked"}


async def test_recovery_marks_interrupted_write_unknown_and_does_not_repeat_it(
    client: httpx.AsyncClient, container: AsyncContainer, settings: Settings
) -> None:
    run_id = (
        await client.post("/reviews", json=review_body("att-crash"), headers={"Idempotency-Key": "review:crash"})
    ).json()["run_id"]
    queue = await container.get(RunQueue)
    # A worker claims the run, starts POST /register for r1 and dies without finishing it.
    claimed = await queue.claim(worker_id="dead-worker", lease_s=1)
    assert claimed is not None and str(claimed.run.id) == run_id
    journal = await container.get(ToolJournal)
    await journal.start_call(
        run_id=UUID(run_id),
        scope="req:r1",
        tool="app_http_request",
        effect=ToolEffect.WRITE,
        args={"method": "POST", "path": "/register"},
    )
    factory = await container.get(async_sessionmaker[AsyncSession])
    async with factory() as session:
        await session.execute(
            text("UPDATE agent_runs SET lease_expires_at = now() - interval '1 second' WHERE id = :id"), {"id": run_id}
        )
        await session.commit()

    assert await (await worker(container, settings)).process_next()
    run = (await client.get(f"/runs/{run_id}")).json()
    assert run["status"] in {"completed", "partial"}
    calls = await journal.list_calls(UUID(run_id))
    r1_writes = [c for c in calls if c.scope == "req:r1" and c.effect is ToolEffect.WRITE]
    assert [c.status for c in r1_writes].count(ToolCallStatus.UNKNOWN) == 1
    assert all(c.status is not ToolCallStatus.FINISHED for c in r1_writes)
    r1 = next(r for r in run["result"]["teacher"]["requirements"] if r["requirement_id"] == "r1")
    assert r1["status"] != "passed"
    async with factory() as session:
        count = await session.execute(text("SELECT recovery_count FROM agent_runs WHERE id = :id"), {"id": run_id})
        assert count.scalar_one() == 1


async def test_submission_chat_and_document_inspect(client: httpx.AsyncClient, file_server: str) -> None:
    doc = document(file_server, "otchet_lab3.pdf")
    inspected = (await client.post("/documents/inspect", json=doc)).json()
    assert inspected["page_count"] == 4
    assert {"title": "Архитектура системы", "level": 1, "page": 2} in inspected["outline"]
    bad = await client.post("/documents/inspect", json={**doc, "sha256": "0" * 64})
    assert bad.status_code == 422

    session = (await client.post("/submission-chats", json={"attempt_id": f"att-{uuid4().hex[:6]}"})).json()
    response = await client.post(
        f"/submission-chats/{session['session_id']}/messages",
        json={"text": "Где описана архитектура?", "submission_format": "file", "document": doc},
        headers={"Idempotency-Key": "sub:1"},
    )
    events = parse_sse(response.text)
    completed = next(data for name, data in events if name == "message_completed")
    assert "стр. 2" in completed["text"]
    assert completed["evidence"] and completed["evidence"][0]["kind"] == "page"
