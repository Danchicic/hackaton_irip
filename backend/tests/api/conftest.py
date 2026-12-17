"""API tests run the real application against a throwaway PostgreSQL, never the stand's database.

External services (agents, MinIO, Redis, task queue, GitHub) are replaced by fakes. By default a PostgreSQL
container is started for the session through testcontainers; TEST_ADMIN_DSN points the tests at another
dedicated server instead. Without Docker the tests are skipped.
"""

import os
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import date, timedelta

import asyncpg
import httpx
import pytest
from dishka import AsyncContainer, Provider, Scope, provide
from dishka.integrations.fastapi import FastapiProvider
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from skillproof.application.academic.seed import (
    SeedCourse,
    SeedData,
    SeedImporter,
    SeedInstitute,
    SeedLoad,
    SeedSemester,
    SeedUser,
)
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.code_hosting import CodeHostingChecker
from skillproof.application.interfaces.detector import DetectorClient
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.sandbox import SandboxProvider
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.tasks import TaskQueue
from skillproof.config import Settings
from skillproof.domain.identity.entities import Role
from skillproof.infrastructure.db.mapping import map_entities
from skillproof.infrastructure.db.tables import metadata
from skillproof.ioc import build_container
from skillproof.main import create_app
from tests.fakes.adapters import (
    FakeDetectorClient,
    FakeSandboxProvider,
    InMemoryStorage,
    PublicRepositories,
    RecordingEventPublisher,
    RecordingTaskQueue,
    StubAgentClient,
)

POSTGRES_IMAGE = "mirror.gcr.io/library/postgres:17.12-alpine"
TEST_DB = f"skillproof_test_{uuid.uuid4().hex[:8]}"
PASSWORD = "secret-pass-1"


class FakesProvider(Provider):
    scope = Scope.APP
    storage = provide(InMemoryStorage, provides=FileStorage)
    tasks = provide(RecordingTaskQueue, provides=TaskQueue)
    events = provide(RecordingEventPublisher, provides=EventPublisher)
    agents = provide(StubAgentClient, provides=AgentClient)
    hosting = provide(PublicRepositories, provides=CodeHostingChecker)
    detector = provide(FakeDetectorClient, provides=DetectorClient)
    sandboxes = provide(FakeSandboxProvider, provides=SandboxProvider)


@pytest.fixture(scope="session")
def admin_dsn() -> Iterator[str]:
    explicit = os.environ.get("TEST_ADMIN_DSN")
    if explicit:
        yield explicit
        return
    # Docker Desktop exposes the socket under ~/.docker/run, which Ryuk cannot mount; inside the VM it is here.
    os.environ.setdefault("TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE", "/var/run/docker.sock")
    from testcontainers.community.postgres import PostgresContainer

    postgres = PostgresContainer(POSTGRES_IMAGE, username="test", password="test", dbname="test", driver=None)
    try:
        postgres.start()
    except Exception as exc:  # noqa: BLE001 - any Docker failure means "no database for these tests"
        pytest.skip(f"Docker is unavailable for the test PostgreSQL: {type(exc).__name__}")
    try:
        yield postgres.get_connection_url()
    finally:
        postgres.stop()


@pytest.fixture(scope="session")
async def database_url(admin_dsn: str) -> AsyncIterator[str]:
    try:
        admin = await asyncpg.connect(admin_dsn, timeout=10)
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"PostgreSQL is not reachable ({type(exc).__name__})")
    await admin.execute(f'CREATE DATABASE "{TEST_DB}"')
    url = admin_dsn.replace("postgresql://", "postgresql+asyncpg://").rsplit("/", 1)[0] + f"/{TEST_DB}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
        await conn.run_sync(metadata.create_all)
    await engine.dispose()
    yield url
    await admin.execute(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)')
    await admin.close()


@pytest.fixture(scope="session")
async def container(database_url: str) -> AsyncIterator[AsyncContainer]:
    settings = Settings(
        env="test",
        database_url=database_url,
        cookie_secure=False,
        jwt_secret="test-secret-test-secret-test-secret-42",
        github_check_enabled=False,
        ai_detection_code_enabled=True,
        ai_detection_text_enabled=True,
        _env_file=None,
    )
    map_entities()
    container = build_container(FakesProvider(), FastapiProvider(), settings=settings)
    async with container() as request:
        importer = await request.get(SeedImporter)
        await importer.import_seed(_seed(), sync_memory=False)
    yield container
    await container.close()


@pytest.fixture(scope="session")
async def client(container: AsyncContainer) -> AsyncIterator[httpx.AsyncClient]:
    settings = await container.get(Settings)
    app = create_app(settings, container, listen_events=False)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


def _seed() -> SeedData:
    def user(login: str, role: Role, group: str | None = None) -> SeedUser:
        return SeedUser(login=login, full_name=login, short_name=login, role=role, password=PASSWORD, group=group)

    today = date.today()
    return SeedData(
        institutes=[SeedInstitute(code="T", name="Test", courses=[SeedCourse(number=1, groups=["G-1", "G-2"])])],
        disciplines=["Testing"],
        semesters=[SeedSemester("Test term", today - timedelta(days=30), today + timedelta(days=90), current=True)],
        users=[
            user("t1", Role.TEACHER),
            user("t2", Role.TEACHER),
            user("s1", Role.STUDENT, "G-1"),
            user("s2", Role.STUDENT, "G-1"),
            user("s3", Role.STUDENT, "G-2"),
        ],
        teaching_load=[
            SeedLoad(teacher="t1", discipline="Testing", groups=["G-1"]),
            SeedLoad(teacher="t2", discipline="Testing", groups=["G-2"]),
        ],
    )


async def login(client: httpx.AsyncClient, user: str) -> dict[str, str]:
    response = await client.post("/api/auth/login", json={"login": user, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"authorization": f"Bearer {response.json()['access_token']}"}
