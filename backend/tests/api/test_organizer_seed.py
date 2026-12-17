"""`skillproof organizer`: the kit is imported once; a repeated start changes nothing and restores the passwords."""

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import httpx
import yaml
from dishka import AsyncContainer

from skillproof.application.academic.organizer import OrganizerSeeder, new_kit
from skillproof.application.academic.seed import SeedSemester, UserAdminService
from skillproof.application.interfaces.tasks import RUN_PIPELINE, TaskQueue
from skillproof.presentation.cli.seed_file import parse_seed

KIT = Path(__file__).resolve().parents[3] / "organizer-kit"


def _kit():
    raw = yaml.safe_load((KIT / "seed.yaml").read_text(encoding="utf-8"))
    structure = parse_seed(raw["structure"])
    # Keep the shared test database on its own current semester.
    today = date.today()
    term = SeedSemester("Test term", today - timedelta(days=30), today + timedelta(days=90), current=True)
    return new_kit(replace(structure, semesters=[term]), raw["assignments"], KIT)


async def _seed(container: AsyncContainer):
    async with container() as request:
        return await (await request.get(OrganizerSeeder)).run(_kit())


async def _login(client: httpx.AsyncClient, login: str, password: str) -> httpx.Response:
    return await client.post("/api/auth/login", json={"login": login, "password": password})


async def test_organizer_kit_is_idempotent_and_password_is_login(
    container: AsyncContainer, client: httpx.AsyncClient
) -> None:
    first = await _seed(container)
    assert first.created_users == 4
    assert len(first.assignments_created) == 5
    assert first.submissions_created == []

    login = await _login(client, "teacher", "teacher")
    assert login.status_code == 200
    headers = {"authorization": f"Bearer {login.json()['access_token']}"}
    titles = {item["title"] for item in (await client.get("/api/teacher/assignments", headers=headers)).json()["items"]}
    assert "ЛР 1. Сумма положительных чисел" in titles
    assert (await _login(client, "student2", "student2")).status_code == 200

    queue = await container.get(TaskQueue)
    pipelines = sum(1 for name, _ in queue.tasks if name == RUN_PIPELINE)  # type: ignore[attr-defined]

    # A changed password does not survive the next start: the kit is the source of truth.
    async with container() as request:
        await (await request.get(UserAdminService)).set_password("student1", "changed-password-1")
    second = await _seed(container)
    assert second.created_users == 0
    assert second.assignments_created == []
    assert second.submissions_created == []
    assert sum(1 for name, _ in queue.tasks if name == RUN_PIPELINE) == pipelines  # type: ignore[attr-defined]
    assert (await _login(client, "student1", "student1")).status_code == 200
    assert (await _login(client, "student1", "changed-password-1")).status_code == 401
