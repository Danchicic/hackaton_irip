"""Wrong input, repeated actions and lost responses (docs/specs/irip-final/01-product.md, «Поведение интерфейса»).

A repeated click or a retry after a lost response must give one unambiguous result without hidden duplicates;
a deliberate resubmission stays a separate attempt. Invalid input is rejected with the field to fix and
leaves no record behind.
"""

import asyncio
import uuid
from dataclasses import dataclass
from datetime import date, timedelta

import httpx
import pytest

from skillproof.application.academic.demo_files import make_pdf
from tests.api.conftest import login


@dataclass(frozen=True)
class Work:
    assignment_id: str
    t1: dict[str, str]
    s1: dict[str, str]
    s2: dict[str, str]


@pytest.fixture(scope="module")
async def work(client: httpx.AsyncClient) -> Work:
    t1, s1, s2 = await login(client, "t1"), await login(client, "s1"), await login(client, "s2")
    load = (await client.get("/api/teacher/teaching-load", headers=t1)).json()
    discipline = load["disciplines"][0]
    created = await client.post(
        "/api/teacher/assignments",
        headers=t1,
        json={
            "title": "Repeat test",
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
    question = {"kind": "open", "text": "Open question", "reference_answer": "ref"}
    assert (await client.post(f"{base}/questions", headers=t1, json=question)).status_code == 201
    assert (await client.post(f"/api/teacher/assignments/{aid}/publish", headers=t1)).status_code == 200
    return Work(aid, t1, s1, s2)


async def _upload(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    upload = await client.post(
        "/api/files",
        headers=headers,
        data={"kind": "submission"},
        files={"file": ("work.pdf", make_pdf("work", 1), "application/pdf")},
    )
    assert upload.status_code == 201, upload.text
    return str(upload.json()["id"])


async def _submit(
    client: httpx.AsyncClient, work: Work, headers: dict[str, str], file_id: str, key: str | None
) -> httpx.Response:
    extra = {"idempotency-key": key} if key else {}
    return await client.post(
        f"/api/student/assignments/{work.assignment_id}/submissions",
        headers=headers | extra,
        json={"file_id": file_id},
    )


async def _row(client: httpx.AsyncClient, work: Work, student: str) -> dict[str, object]:
    rows = (await client.get(f"/api/teacher/assignments/{work.assignment_id}/submissions", headers=work.t1)).json()
    return next(r for r in rows["items"] if r["student"]["full_name"] == student)


async def test_retry_with_same_idempotency_key_creates_one_attempt(client: httpx.AsyncClient, work: Work) -> None:
    file_id = await _upload(client, work.s1)
    key = str(uuid.uuid4())
    first = await _submit(client, work, work.s1, file_id, key)
    assert first.status_code == 201, first.text
    # the response was lost: the client repeats the very same request
    again = await _submit(client, work, work.s1, file_id, key)
    assert again.status_code == 201, again.text
    assert again.headers.get("idempotent-replayed") == "true"
    assert again.json()["attempt"]["id"] == first.json()["attempt"]["id"]
    assert [a["number"] for a in again.json()["attempts"]] == [1]

    # a deliberate resubmission is a new operation with a new key: a separate, distinguishable attempt
    resubmitted = await _submit(client, work, work.s1, await _upload(client, work.s1), str(uuid.uuid4()))
    assert resubmitted.status_code == 201, resubmitted.text
    body = resubmitted.json()
    assert body["attempt"]["number"] == 2
    assert sorted(a["number"] for a in body["attempts"]) == [1, 2]

    # list and card agree on the current attempt for the teacher
    row = await _row(client, work, "s1")
    detail = (await client.get(f"/api/teacher/submissions/{row['submission_id']}", headers=work.t1)).json()
    assert detail["attempt"]["number"] == 2
    assert detail["attempts_count"] == 2
    assert row["submitted_at"] == detail["attempt"]["submitted_at"]


async def test_concurrent_double_submit_creates_one_attempt(client: httpx.AsyncClient, work: Work) -> None:
    file_id = await _upload(client, work.s2)
    key = str(uuid.uuid4())
    responses = await asyncio.gather(*(_submit(client, work, work.s2, file_id, key) for _ in range(4)))
    assert [r.status_code for r in responses] == [201] * 4, [r.text for r in responses]
    assert len({r.json()["attempt"]["id"] for r in responses}) == 1
    final = (await client.get(f"/api/student/assignments/{work.assignment_id}/submission", headers=work.s2)).json()
    assert [a["number"] for a in final["attempts"]] == [1]


async def test_concurrent_submits_without_key_do_not_crash(client: httpx.AsyncClient, work: Work) -> None:
    """Old clients without a key: every request is a separate attempt, numbered without gaps or 500s."""
    s1 = work.s1
    before = (await client.get(f"/api/student/assignments/{work.assignment_id}/submission", headers=s1)).json()
    file_ids = [await _upload(client, s1) for _ in range(3)]
    responses = await asyncio.gather(*(_submit(client, work, s1, fid, None) for fid in file_ids))
    assert [r.status_code for r in responses] == [201] * 3, [r.text for r in responses]
    after = (await client.get(f"/api/student/assignments/{work.assignment_id}/submission", headers=s1)).json()
    numbers = sorted(a["number"] for a in after["attempts"])
    assert numbers == list(range(1, len(before["attempts"]) + 4))


async def test_comment_without_grade_is_rejected_and_saved_after_fix(client: httpx.AsyncClient, work: Work) -> None:
    row = await _row(client, work, "s2")
    url = f"/api/teacher/submissions/{row['submission_id']}/grade"
    missing = await client.put(url, headers=work.t1, json={"comment": "Хорошая работа"})
    assert missing.status_code == 422
    problem = missing.json()
    assert problem["code"] == "validation.failed"
    assert [e["field"] for e in problem["errors"]] == ["value"]
    assert problem["errors"][0]["message"] == "Выберите оценку от 1 до 5"
    # nothing was stored
    detail = (await client.get(f"/api/teacher/submissions/{row['submission_id']}", headers=work.t1)).json()
    assert detail["grade"] is None

    saved = await client.put(url, headers=work.t1, json={"value": 4, "comment": "Хорошая работа"})
    assert saved.status_code == 200, saved.text
    assert (saved.json()["value"], saved.json()["comment"]) == (4, "Хорошая работа")

    # both roles see the same value and comment after a reload
    detail = (await client.get(f"/api/teacher/submissions/{row['submission_id']}", headers=work.t1)).json()
    assert (detail["grade"]["value"], detail["grade"]["comment"]) == (4, "Хорошая работа")
    assert (await _row(client, work, "s2"))["grade"] == 4
    student = (await client.get(f"/api/student/assignments/{work.assignment_id}/submission", headers=work.s2)).json()
    assert (student["grade"]["value"], student["grade"]["comment"]) == (4, "Хорошая работа")


async def test_out_of_range_grade_explains_the_fix(client: httpx.AsyncClient, work: Work) -> None:
    row = await _row(client, work, "s1")
    response = await client.put(
        f"/api/teacher/submissions/{row['submission_id']}/grade", headers=work.t1, json={"value": 7}
    )
    assert response.status_code == 422
    assert response.json()["errors"] == [
        {"field": "value", "message": "Выберите оценку от 1 до 5", "code": "less_than_equal"}
    ]


async def test_double_grade_save_gives_one_grade(client: httpx.AsyncClient, work: Work) -> None:
    row = await _row(client, work, "s1")
    url = f"/api/teacher/submissions/{row['submission_id']}/grade"
    body = {"value": 5, "comment": "Отлично"}
    responses = await asyncio.gather(*(client.put(url, headers=work.t1, json=body) for _ in range(4)))
    assert [r.status_code for r in responses] == [200] * 4, [r.text for r in responses]
    detail = (await client.get(f"/api/teacher/submissions/{row['submission_id']}", headers=work.t1)).json()
    assert (detail["grade"]["value"], detail["grade"]["comment"]) == (5, "Отлично")
    attempts = (await client.get(f"/api/teacher/submissions/{row['submission_id']}/attempts", headers=work.t1)).json()
    current = [a["grade"] for a in attempts["items"] if a["number"] == detail["attempt"]["number"]]
    assert [(g["value"], g["comment"]) for g in current] == [(5, "Отлично")]


async def test_double_question_generation_starts_one_request(client: httpx.AsyncClient, work: Work) -> None:
    from skillproof.application.interfaces.uow import UnitOfWork
    from skillproof.domain.reviews.entities import ReviewRun, RunStatus

    row = await _row(client, work, "s2")
    sid = row["submission_id"]
    container = client._transport.app.state.dishka_container  # type: ignore[attr-defined]
    detail = (await client.get(f"/api/teacher/submissions/{sid}", headers=work.t1)).json()
    async with container() as request:
        uow = await request.get(UnitOfWork)
        uow.review_runs.add(
            ReviewRun(
                attempt_id=uuid.UUID(detail["attempt"]["id"]),
                number=1,
                status=RunStatus.COMPLETED,
                agent_run_id="run-repeat",
                idempotency_key="review:repeat",
            )
        )
        await uow.commit()
    url = f"/api/teacher/submissions/{sid}/individual-questions/generate"
    responses = await asyncio.gather(*(client.post(url, headers=work.t1) for _ in range(3)))
    assert [r.status_code for r in responses] == [202] * 3, [r.text for r in responses]
    assert len({r.json()["request_id"] for r in responses}) == 1
