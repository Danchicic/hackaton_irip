"""PostgreSQL and Qdrant for integration tests.

By default the fixtures start throwaway containers through testcontainers. To reuse running
services (for example `agents/compose.yaml`), set AGENTS_TEST_DATABASE_URL and AGENTS_TEST_QDRANT_URL;
the database must be dedicated to tests, migrations are applied to it.
"""

import os
import subprocess
import sys
import threading
from collections.abc import AsyncIterator, Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from dishka import AsyncContainer

from skillproof_agents.config import Settings
from skillproof_agents.ioc import make_container
from skillproof_agents.presentation.api.app import create_app

AGENTS_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = AGENTS_ROOT / "tests" / "fixtures"
TOKEN = "integration-token"
# Docker Desktop exposes the socket under ~/.docker/run, which Ryuk cannot mount; inside the VM it is here.
os.environ.setdefault("TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE", "/var/run/docker.sock")


@pytest.fixture(scope="session")
def services() -> Iterator[tuple[str, str]]:
    database_url = os.environ.get("AGENTS_TEST_DATABASE_URL")
    qdrant_url = os.environ.get("AGENTS_TEST_QDRANT_URL")
    if database_url and qdrant_url:
        yield database_url, qdrant_url
        return
    try:
        from testcontainers.core.container import DockerContainer
        from testcontainers.core.wait_strategies import HttpWaitStrategy
        from testcontainers.postgres import PostgresContainer
    except ImportError:  # pragma: no cover
        pytest.skip("testcontainers is not installed")
    try:
        postgres = PostgresContainer("postgres:17-alpine", username="agents", password="agents", dbname="agents")
        postgres.start()
    except Exception as exc:
        pytest.skip(f"Docker is unavailable: {exc}")
    qdrant = (
        DockerContainer("qdrant/qdrant:v1.20.0")
        .with_exposed_ports(6333)
        .waiting_for(HttpWaitStrategy(6333, "/readyz").for_status_code(200))
    )
    qdrant.start()
    try:
        host = postgres.get_container_host_ip()
        url = f"postgresql+psycopg://agents:agents@{host}:{postgres.get_exposed_port(5432)}/agents"
        yield url, f"http://{qdrant.get_container_host_ip()}:{qdrant.get_exposed_port(6333)}"
    finally:
        qdrant.stop()
        postgres.stop()


@pytest.fixture(scope="session")
def migrated(services: tuple[str, str]) -> tuple[str, str]:
    database_url, _ = services
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=AGENTS_ROOT,
        env={**os.environ, "DATABASE_URL": database_url},
        check=True,
        capture_output=True,
    )
    return services


@pytest.fixture(scope="session")
def file_server() -> Iterator[str]:
    """Serves tests/fixtures over HTTP, like the backend's signed document links."""
    handler = partial(SimpleHTTPRequestHandler, directory=str(FIXTURES))
    handler.log_message = lambda *args, **kwargs: None  # type: ignore[attr-defined]
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(scope="session")
def settings(migrated: tuple[str, str]) -> Settings:
    database_url, qdrant_url = migrated
    return Settings(
        database_url=database_url,
        qdrant_url=qdrant_url,
        qdrant_collection_prefix=f"test_{uuid4().hex[:8]}",
        agents_service_token=TOKEN,  # type: ignore[arg-type]
        llm_provider="fake",
        sandbox_client="fake",
        worker_lease_s=30,
    )


@pytest.fixture(scope="session")
async def container(settings: Settings) -> AsyncIterator[AsyncContainer]:
    container = make_container(settings)
    yield container
    await container.close()


@pytest.fixture(scope="session")
async def client(container: AsyncContainer) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(container)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://agents", headers={"Authorization": f"Bearer {TOKEN}"}, timeout=60
        ) as http:
            yield http


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    import json

    events = []
    for block in body.strip().split("\n\n"):
        lines = block.splitlines()
        names = [line[6:].strip() for line in lines if line.startswith("event:")]
        data = [line[5:].strip() for line in lines if line.startswith("data:")]
        if names and data:
            events.append((names[0], json.loads(data[0])))
    return events
