"""Story 2: a technical failure of the automatic check is a state with a next step for the student, never a
remark about the work; an empty submission creates no attempt."""

from datetime import date, timedelta
from typing import Any

import httpx
from dishka import AsyncContainer

from skillproof.application.dto.agents import AgentRunState
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.tasks import START_REVIEW
from skillproof.application.reviews.review import ReviewService
from skillproof.domain.reviews.entities import RunStatus
from skillproof.domain.reviews.rules import AUTOCHECK_FAILED_NOTICE, AUTOCHECK_PARTIAL_NOTICE
from tests.api.conftest import login
from tests.api.test_agent_integration import run_tasks
from tests.fakes.adapters import StubAgentClient


async def published_auto(client: httpx.AsyncClient, title: str, texts: list[str]) -> tuple[str, list[str]]:
    t1 = await login(client, "t1")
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
            "submission_format": "file",
            "feedback_mode": "auto",
        },
    )
    aid = str(created.json()["assignment_id"])
    for text in texts:
        added = await client.post(f"/api/teacher/assignments/{aid}/draft/requirements", headers=t1, json={"text": text})
        assert added.status_code == 201
    assert (await client.post(f"/api/teacher/assignments/{aid}/publish", headers=t1)).status_code == 200
    detail = (await client.get(f"/api/teacher/assignments/{aid}", headers=t1)).json()
    return aid, [str(r["id"]) for r in sorted(detail["requirements"], key=lambda r: r["position"])]


async def submit_and_review(
    client: httpx.AsyncClient, container: AsyncContainer, aid: str, state: AgentRunState, student: str = "s2"
) -> dict[str, Any]:
    s = await login(client, student)
    upload = await client.post(
        "/api/files", headers=s, data={"kind": "submission"}, files={"file": ("w.txt", b"synthetic", "text/plain")}
    )
    submitted = await client.post(
        f"/api/student/assignments/{aid}/submissions", headers=s, json={"file_id": upload.json()["id"]}
    )
    assert submitted.status_code == 201, submitted.text
    stub = await container.get(AgentClient)
    assert isinstance(stub, StubAgentClient)
    stub.review_result = state
    await run_tasks(container, START_REVIEW)
    async with container() as request:
        await (await request.get(ReviewService)).poll()
    stub.review_result = None
    return dict((await client.get(f"/api/student/assignments/{aid}/submission", headers=s)).json())


async def test_empty_submission_creates_no_attempt(client: httpx.AsyncClient) -> None:
    aid, _ = await published_auto(client, "Empty submit", ["Есть отчёт"])
    s = await login(client, "s1")
    refused = await client.post(f"/api/student/assignments/{aid}/submissions", headers=s, json={})
    assert refused.status_code == 422
    assert (await client.get(f"/api/student/assignments/{aid}/submission", headers=s)).status_code == 404
    assignment = (await client.get(f"/api/student/assignments/{aid}", headers=s)).json()
    assert assignment["status"] == "not_submitted"


async def test_failed_review_tells_the_student_it_is_not_their_fault(
    client: httpx.AsyncClient, container: AsyncContainer
) -> None:
    aid, _ = await published_auto(client, "Model failure", ["Есть отчёт"])
    failed = AgentRunState(run_id="", status=RunStatus.FAILED, error={"code": "llm.unavailable", "message": "402"})
    view = await submit_and_review(client, container, aid, failed)
    assert view["autocheck_notice"] == AUTOCHECK_FAILED_NOTICE
    assert view["feedback"] == []
    assert "402" not in str(view)


async def test_remark_only_for_a_confirmed_violation(client: httpx.AsyncClient, container: AsyncContainer) -> None:
    aid, (r_failed, r_unchecked) = await published_auto(
        client, "Remarks only for failures", ["GET /users без авторизации → 401", "POST /register → 201"]
    )
    result = {
        "teacher": {
            "requirements": [
                {"requirement_id": r_failed, "status": "failed", "explanation": "200", "evidence_ids": []},
                {"requirement_id": r_unchecked, "status": "not_checked", "explanation": "сбой", "evidence_ids": []},
            ],
            "requirements_passed": 0,
            "requirements_total": 2,
        },
        "student": {
            "feedback": [
                {"requirement_id": r_failed, "text": "Список пользователей доступен без авторизации"},
                # Must never reach the student: the requirement was not checked because of a launch error.
                {"requirement_id": r_unchecked, "text": "Регистрация не работает"},
                {"requirement_id": "not-a-requirement", "text": "Что-то не так"},
            ]
        },
    }
    view = await submit_and_review(
        client, container, aid, AgentRunState(run_id="", status=RunStatus.PARTIAL, result=result), student="s1"
    )
    assert [f["text"] for f in view["feedback"]] == ["Список пользователей доступен без авторизации"]
    assert view["autocheck_notice"] == AUTOCHECK_PARTIAL_NOTICE
