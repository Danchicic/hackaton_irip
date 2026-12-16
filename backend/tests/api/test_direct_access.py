"""Direct links (01-product.md, «Поведение интерфейса»): a copied teacher URL, another student's object or a closed
source file gives a student no foreign data and changes no state."""

import json
import uuid

import httpx

from tests.api.test_access import REFERENCE, SECRET_KEYS, World

# the module-scoped `world` fixture of test_access, registered here under the import name
from tests.api.test_access import world as access_world  # noqa: F401

STUDENT_FORBIDDEN_READS = (
    "",
    "/attempts",
    "/questions",
    "/individual-questions",
    "/feedback",
    "/chat/messages",
    "/source/tree",
    "/source/file?path=work.pdf",
)


def _no_data(response: httpx.Response) -> None:
    assert response.status_code in (403, 404), response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    body = json.dumps(response.json())
    assert REFERENCE not in body
    assert not any(key in body for key in SECRET_KEYS)
    assert set(response.json()) <= {"type", "title", "status", "detail", "code", "errors"}


async def test_student_gets_no_teacher_data_through_direct_urls(client: httpx.AsyncClient, access_world: World) -> None:  # noqa: F811
    world = access_world
    base = f"/api/teacher/submissions/{world.submission_id}"
    for suffix in STUDENT_FORBIDDEN_READS:
        for student in (world.s1, world.s2):  # the author and a classmate
            _no_data(await client.get(base + suffix, headers=student))
    for url in (
        f"/api/teacher/assignments/{world.assignment_id}",
        f"/api/teacher/assignments/{world.assignment_id}/submissions",
    ):
        _no_data(await client.get(url, headers=world.s1))
    # another teacher's closed source file
    _no_data(await client.get(f"{base}/source/file", params={"path": "work.pdf"}, headers=world.t2))
    _no_data(await client.get(f"/api/files/{world.file_id}/download", headers=world.t2))


async def test_forbidden_changes_are_not_saved(client: httpx.AsyncClient, access_world: World) -> None:  # noqa: F811
    world = access_world
    base = f"/api/teacher/submissions/{world.submission_id}"
    before = (await client.get(base, headers=world.t1)).json()
    attempts_before = (await client.get(f"{base}/attempts", headers=world.t1)).json()

    writes = [
        ("PUT", f"{base}/grade", {"value": 5, "comment": "сам себе"}),
        ("POST", f"{base}/individual-questions/visibility", {"visible": True}),
        ("POST", f"{base}/feedback/visibility", {"visible": True}),
        ("PATCH", f"{base}/individual-questions/{uuid.uuid4()}", {"visible_to_student": True}),
        ("POST", f"{base}/review/rerun", None),
        ("POST", f"/api/teacher/assignments/{world.assignment_id}/publish", None),
    ]
    for method, url, body in writes:
        for actor in (world.s1, world.s2):
            _no_data(await client.request(method, url, headers=actor, json=body))
        _no_data(await client.request(method, url, headers=world.t2, json=body))

    after = (await client.get(base, headers=world.t1)).json()
    assert after["grade"] == before["grade"]
    assert after["review"] == before["review"]
    assert (await client.get(f"{base}/attempts", headers=world.t1)).json() == attempts_before
    # another student cannot submit into somebody else's group either
    foreign = await client.post(
        f"/api/student/assignments/{world.assignment_id}/submissions", headers=world.s3, json={"file_id": world.file_id}
    )
    _no_data(foreign)
