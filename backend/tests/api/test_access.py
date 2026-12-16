"""Access rules (docs/backend/prd.md, sections 5.5 and 12)."""

import json
import uuid
from dataclasses import dataclass
from datetime import date, timedelta

import httpx
import pytest

from skillproof.application.academic.demo_files import make_pdf
from tests.api.conftest import login

SECRET_KEYS = ("reference_answer", "correct_option", "basis", "teacher_summary", "explanation", "report")
REFERENCE = "SECRET-REFERENCE-ANSWER"


@dataclass(frozen=True)
class World:
    assignment_id: str
    submission_id: str
    file_id: str
    t1: dict[str, str]
    t2: dict[str, str]
    s1: dict[str, str]
    s2: dict[str, str]
    s3: dict[str, str]


@pytest.fixture(scope="module")
async def world(client: httpx.AsyncClient) -> World:
    t1, t2 = await login(client, "t1"), await login(client, "t2")
    s1, s2, s3 = await login(client, "s1"), await login(client, "s2"), await login(client, "s3")
    load = (await client.get("/api/teacher/teaching-load", headers=t1)).json()
    discipline = load["disciplines"][0]
    created = await client.post(
        "/api/teacher/assignments",
        headers=t1,
        json={
            "title": "Access test",
            "discipline_id": discipline["id"],
            "group_id": discipline["groups"][0]["id"],
            "deadline_date": (date.today() + timedelta(days=7)).isoformat(),
            "submission_format": "file",
        },
    )
    assert created.status_code == 201, created.text
    aid = created.json()["assignment_id"]
    base = f"/api/teacher/assignments/{aid}/draft"
    assert (await client.post(f"{base}/requirements", headers=t1, json={"text": "Has a document"})).status_code == 201
    questions = [
        {"kind": "open", "text": "Open question", "reference_answer": REFERENCE},
        {"kind": "closed", "text": "Closed question", "options": ["a", "b"], "correct_option": 1},
    ]
    for question in questions:
        response = await client.post(f"{base}/questions", headers=t1, json=question)
        assert response.status_code == 201, response.text
    assert (await client.post(f"/api/teacher/assignments/{aid}/publish", headers=t1)).status_code == 200

    upload = await client.post(
        "/api/files",
        headers=s1,
        data={"kind": "submission"},
        files={"file": ("work.pdf", make_pdf("work", 2), "application/pdf")},
    )
    assert upload.status_code == 201, upload.text
    file_id = upload.json()["id"]
    submitted = await client.post(f"/api/student/assignments/{aid}/submissions", headers=s1, json={"file_id": file_id})
    assert submitted.status_code in (200, 201), submitted.text
    rows = (await client.get(f"/api/teacher/assignments/{aid}/submissions", headers=t1)).json()["items"]
    sid = next(r["submission_id"] for r in rows if r["submission_id"])
    return World(aid, sid, file_id, t1, t2, s1, s2, s3)


async def test_requests_without_token_are_rejected(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/me")
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "auth.token.missing"


async def test_student_does_not_see_teacher_material(client: httpx.AsyncClient, world: World) -> None:
    body = (await client.get(f"/api/student/assignments/{world.assignment_id}", headers=world.s1)).json()
    dumped = json.dumps(body)
    assert "Open question" in dumped
    assert "Closed question" not in dumped
    assert REFERENCE not in dumped
    assert not any(key in dumped for key in SECRET_KEYS)


async def test_hidden_questions_and_feedback_appear_only_after_teacher_opens_them(
    client: httpx.AsyncClient, world: World
) -> None:
    from skillproof.application.interfaces.uow import UnitOfWork
    from skillproof.domain.reviews.entities import IndividualQuestion, StudentFeedbackItem

    container = client._transport.app.state.dishka_container  # type: ignore[attr-defined]
    detail = (await client.get(f"/api/teacher/submissions/{world.submission_id}", headers=world.t1)).json()
    attempt_id = uuid.UUID(detail["attempt"]["id"])
    async with container() as request:
        uow = await request.get(UnitOfWork)
        uow.individual_questions.add(
            IndividualQuestion(attempt_id=attempt_id, text="Hidden question", basis="basis", reference_answer=REFERENCE)
        )
        uow.feedback.add(StudentFeedbackItem(attempt_id=attempt_id, text="Hidden remark"))
        await uow.commit()

    url = f"/api/student/assignments/{world.assignment_id}/submission"
    hidden = json.dumps((await client.get(url, headers=world.s1)).json())
    assert "Hidden question" not in hidden
    assert "Hidden remark" not in hidden

    for part in ("individual-questions", "feedback"):
        response = await client.post(
            f"/api/teacher/submissions/{world.submission_id}/{part}/visibility",
            headers=world.t1,
            json={"visible": True},
        )
        assert response.status_code == 200, response.text
    shown = json.dumps((await client.get(url, headers=world.s1)).json())
    assert "Hidden question" in shown
    assert "Hidden remark" in shown
    assert REFERENCE not in shown
    assert not any(key in shown for key in SECRET_KEYS)


async def test_student_cannot_reach_other_submissions(client: httpx.AsyncClient, world: World) -> None:
    own = await client.get(f"/api/student/assignments/{world.assignment_id}/submission", headers=world.s2)
    assert own.status_code == 404
    teacher_api = await client.get(f"/api/teacher/submissions/{world.submission_id}", headers=world.s2)
    assert teacher_api.status_code == 403
    other_group = await client.get(f"/api/student/assignments/{world.assignment_id}", headers=world.s3)
    assert other_group.status_code == 404
    download = await client.get(f"/api/files/{world.file_id}/download", headers=world.s2)
    assert download.status_code == 403
    mine = await client.get(f"/api/files/{world.file_id}/download", headers=world.s1)
    assert mine.status_code == 200
    assert "attachment" in mine.headers["content-disposition"]
    assert mine.content


async def test_teacher_cannot_see_foreign_assignment(client: httpx.AsyncClient, world: World) -> None:
    assert (await client.get(f"/api/teacher/assignments/{world.assignment_id}", headers=world.t2)).status_code == 404
    assert (await client.get(f"/api/teacher/submissions/{world.submission_id}", headers=world.t2)).status_code == 404
    listing = (await client.get("/api/teacher/assignments", headers=world.t2)).json()
    assert all(item["id"] != world.assignment_id for item in listing["items"])
    grade = await client.put(
        f"/api/teacher/submissions/{world.submission_id}/grade", headers=world.t2, json={"value": 5}
    )
    assert grade.status_code == 404


async def test_sandbox_token_does_not_open_another_sandbox(client: httpx.AsyncClient, world: World) -> None:
    from skillproof.application.interfaces.security import TokenService

    container = client._transport.app.state.dishka_container  # type: ignore[attr-defined]
    tokens = await container.get(TokenService)
    token = tokens.issue_sandbox_token(uuid.uuid4(), uuid.uuid4(), timedelta(minutes=5))
    response = await client.post(
        f"/internal/sandboxes/{uuid.uuid4()}/exec",
        headers={"authorization": f"Bearer {token}"},
        json={"cmd": ["id"]},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "sandbox.token.wrong_sandbox"
