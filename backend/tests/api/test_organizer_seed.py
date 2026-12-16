"""`skillproof organizer`: the organiser kit is imported once; a repeated start changes nothing it created."""

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import httpx
import yaml
from dishka import AsyncContainer

from skillproof.application.academic.organizer import OrganizerSeeder, new_kit
from skillproof.application.academic.seed import SeedSemester
from skillproof.application.interfaces.tasks import RUN_PIPELINE, TaskQueue
from skillproof.domain.identity.entities import Role
from skillproof.presentation.cli.seed_file import parse_seed

KIT = Path(__file__).resolve().parents[3] / "organizer-kit"
TEACHER_PASSWORD = "kit-teacher-pass-1"
STUDENT_PASSWORD = "kit-student-pass-1"


def _kit():
    raw = yaml.safe_load((KIT / "seed.yaml").read_text(encoding="utf-8"))
    structure = parse_seed(raw["structure"])
    # Keep the shared test database on its own current semester.
    today = date.today()
    term = SeedSemester("Test term", today - timedelta(days=30), today + timedelta(days=90), current=True)
    return new_kit(replace(structure, semesters=[term]), raw["assignments"], KIT)


async def _seed(container: AsyncContainer, passwords: dict[Role, str]):
    async with container() as request:
        return await (await request.get(OrganizerSeeder)).run(_kit(), passwords)


async def test_organizer_kit_is_idempotent_and_keeps_passwords(
    container: AsyncContainer, client: httpx.AsyncClient
) -> None:
    first = await _seed(container, {Role.TEACHER: TEACHER_PASSWORD, Role.STUDENT: STUDENT_PASSWORD})
    assert first.created_users == 10
    assert len(first.assignments_created) == 5
    assert len(first.submissions_created) == 4

    login = await client.post("/api/auth/login", json={"login": "teacher", "password": TEACHER_PASSWORD})
    assert login.status_code == 200
    headers = {"authorization": f"Bearer {login.json()['access_token']}"}
    titles = {item["title"] for item in (await client.get("/api/teacher/assignments", headers=headers)).json()["items"]}
    assert "ЛР 1. Сумма положительных чисел" in titles

    queue = await container.get(TaskQueue)
    pipelines = sum(1 for name, _ in queue.tasks if name == RUN_PIPELINE)  # type: ignore[attr-defined]

    # A second start with other passwords in the environment: nothing new, old passwords still work.
    second = await _seed(container, {Role.TEACHER: "another-pass-123", Role.STUDENT: "another-pass-123"})
    assert second.created_users == 0
    assert second.assignments_created == []
    assert second.submissions_created == []
    assert second.submissions_kept == 4
    assert sum(1 for name, _ in queue.tasks if name == RUN_PIPELINE) == pipelines  # type: ignore[attr-defined]
    again = await client.post("/api/auth/login", json={"login": "student6", "password": STUDENT_PASSWORD})
    assert again.status_code == 200
