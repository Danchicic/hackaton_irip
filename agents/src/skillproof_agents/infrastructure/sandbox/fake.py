"""In-memory sandbox with a synthetic student app (SANDBOX_CLIENT=fake and tests).

The app is a small user registration API with a deliberate defect: the registration
response contains `password_hash`. A `gateway_url` containing `clean` gives a correct app,
one containing `unavailable` emulates `503 sandbox.not_ready`.
"""

import json
import posixpath
import re
from collections.abc import Callable
from typing import Any
from uuid import UUID

from skillproof_agents.application.dto import SandboxRef
from skillproof_agents.application.interfaces.sandbox import (
    DeleteResult,
    DeployResult,
    ExecResult,
    FileContent,
    FileEntry,
    HttpResult,
    SandboxClient,
    SandboxClientFactory,
    SandboxRequestError,
    SandboxUnavailableError,
    WriteResult,
)

FAKE_HASH = "$2b$12$" + "Q" * 53

MAIN_PY = """from fastapi import FastAPI, Header, HTTPException

from app.security import hash_password

app = FastAPI()
USERS: dict[str, dict] = {}


@app.post("/register", status_code=201)
def register(data: dict):
    if data["email"] in USERS:
        raise HTTPException(status_code=409, detail="user exists")
    user = {"id": len(USERS) + 1, "email": data["email"], "password_hash": hash_password(data["password"])}
    USERS[data["email"]] = user
    return user


@app.get("/users")
def list_users(authorization: str | None = Header(default=None)):
    if authorization is None:
        raise HTTPException(status_code=401, detail="unauthorized")
    return [{"id": u["id"], "email": u["email"]} for u in USERS.values()]


@app.post("/login")
def login(data: dict):
    user = USERS.get(data.get("email"))
    if user is None:
        raise HTTPException(status_code=401, detail="bad credentials")
    return {"access_token": "synthetic"}
"""

SECURITY_PY = """import bcrypt


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
"""

TEST_PY = """from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_register_returns_201():
    assert client.post("/register", json={"email": "a@example.com", "password": "x"}).status_code == 201


def test_duplicate_returns_409():
    client.post("/register", json={"email": "b@example.com", "password": "x"})
    assert client.post("/register", json={"email": "b@example.com", "password": "x"}).status_code == 409


def test_users_requires_auth():
    assert client.get("/users").status_code == 401
"""

README = """# Lab 3: users API

Синтетический учебный проект для демонстрации SkillProof.
Регистрация: POST /register, список пользователей: GET /users (нужна авторизация).
"""

PYPROJECT = """[project]
name = "lab3"
version = "0.1.0"
dependencies = ["fastapi", "bcrypt"]
"""


COMPOSE_YML = """services:
  api:
    build: .
    ports:
      - "8000:8000"
    depends_on:
      - db
  db:
    image: postgres:16
"""


def synthetic_files(*, leak_hash: bool) -> dict[str, str]:
    main = MAIN_PY
    if not leak_hash:
        main = main.replace("    return user\n", '    return {"id": user["id"], "email": user["email"]}\n')
    return {
        "README.md": README,
        "pyproject.toml": PYPROJECT,
        "docker-compose.yml": COMPOSE_YML,
        "app/__init__.py": "",
        "app/main.py": main,
        "app/security.py": SECURITY_PY,
        "tests/test_api.py": TEST_PY,
    }


class SyntheticApp:
    def __init__(self, *, leak_hash: bool, allow_duplicates: bool = False) -> None:
        self.leak_hash = leak_hash
        # Control fixture of story 4: a repeated registration is accepted again with 201 instead of 409.
        self.allow_duplicates = allow_duplicates
        self.users: dict[str, dict[str, Any]] = {}
        self.log: list[str] = ["INFO:     Started server process [1]", "INFO:     Application startup complete."]

    def handle(self, method: str, path: str, headers: dict[str, str], body: Any) -> tuple[int, Any]:
        status, payload = self._route(method, path.split("?")[0], {k.lower(): v for k, v in headers.items()}, body)
        self.log.append(f'INFO:     127.0.0.1 - "{method} {path} HTTP/1.1" {status}')
        return status, payload

    def _route(self, method: str, path: str, headers: dict[str, str], body: Any) -> tuple[int, Any]:
        if path == "/register" and method == "POST":
            if not isinstance(body, dict) or "email" not in body or "password" not in body:
                return 422, {"detail": "email and password required"}
            if body["email"] in self.users and not self.allow_duplicates:
                self.log.append(f"WARNING:  duplicate registration for {body['email']}")
                return 409, {"detail": "user exists"}
            user = {"id": len(self.users) + 1, "email": body["email"], "password_hash": FAKE_HASH}
            self.users[body["email"]] = user
            if self.leak_hash:
                return 201, user
            return 201, {"id": user["id"], "email": user["email"]}
        if path == "/users" and method == "GET":
            if "authorization" not in headers:
                return 401, {"detail": "unauthorized"}
            return 200, [{"id": u["id"], "email": u["email"]} for u in self.users.values()]
        if path == "/login" and method == "POST":
            email = body.get("email") if isinstance(body, dict) else None
            return (200, {"access_token": "synthetic"}) if email in self.users else (401, {"detail": "bad credentials"})
        return 404, {"detail": "Not Found"}


class FakeSandboxClient(SandboxClient):
    def __init__(
        self,
        *,
        files: dict[str, str] | None = None,
        app: SyntheticApp | None = None,
        workdir: str = "/workspace",
        unavailable: str | None = None,
        tests_output: str | None = None,
        tests_exit_code: int = 0,
        compose_services: dict[str, str | None] | None = None,
        on_call: Callable[[str], None] | None = None,
        stopped: bool = False,
        deploy_fails: bool = False,
    ) -> None:
        leak = app.leak_hash if app is not None else True
        self.files = files if files is not None else synthetic_files(leak_hash=leak)
        self.app = app or SyntheticApp(leak_hash=leak)
        self._workdir = workdir
        self.unavailable = unavailable
        self.tests_output = tests_output or (
            "...\n---------- coverage: platform linux ----------\n"
            "Name              Stmts   Miss  Cover\n-------------------------------------\n"
            "app/main.py          24      3    88%\nTOTAL                30      4    87%\n\n3 passed in 0.42s\n"
        )
        self.tests_exit_code = tests_exit_code
        # Running compose services: name -> build context relative to the workdir (None: image only).
        self.compose_services = compose_services if compose_services is not None else {"api": ".", "db": None}
        self.calls: list[str] = []
        self.commands: list[list[str]] = []
        self._on_call = on_call
        # A stopped sandbox answers 410 to everything but `deploy`, like the backend gateway.
        self.stopped = stopped
        self.deploy_fails = deploy_fails
        self.deploys = 0

    @property
    def workdir(self) -> str:
        return self._workdir

    def _enter(self, name: str) -> None:
        self.calls.append(name)
        if self._on_call is not None:
            self._on_call(name)
        if self.unavailable:
            raise SandboxUnavailableError(self.unavailable, status_code=503)
        if self.stopped and name != "deploy":
            raise SandboxUnavailableError("410 sandbox.gone", status_code=410)

    async def deploy(self) -> DeployResult:
        self._enter("deploy")
        self.deploys += 1
        if self.deploy_fails:
            self.stopped = True
            return DeployResult(
                status="failed",
                attempt_id="attempt-1",
                attempt_number=1,
                version="archive sha256 " + "a" * 64,
                log_tail="$ docker compose build\nERROR: failed to solve: process exited with code 1",
                duration_ms=1200,
                reason="Команда завершилась с кодом 1",
            )
        # A fresh launch: the app starts with empty state, as after `docker compose up` on a new VM.
        self.stopped = False
        self.app = SyntheticApp(leak_hash=self.app.leak_hash, allow_duplicates=self.app.allow_duplicates)
        return DeployResult(
            status="deployed",
            attempt_id="attempt-1",
            attempt_number=1,
            version="archive sha256 " + "a" * 64,
            services=["api"],
            log_tail="$ docker compose up -d\nВсе сервисы запущены: 1",
            duration_ms=1500,
        )

    def _rel(self, path: str) -> str:
        if path.startswith(self._workdir):
            path = path[len(self._workdir) :]
        return posixpath.normpath(path.lstrip("/") or ".")

    async def exec(self, cmd: list[str], *, cwd: str | None, timeout_s: int) -> ExecResult:
        self._enter("exec")
        self.commands.append(list(cmd))
        if cmd and cmd[0] == "find" and "grep" in cmd:
            return self._grep(cmd)
        if cmd[:2] == ["docker", "compose"]:
            return self._compose(cmd[2:])
        if cmd[:3] == ["python", "-m", "pytest"]:
            return ExecResult(exit_code=self.tests_exit_code, stdout=self.tests_output, stderr="")
        if cmd[:2] == ["sh", "-c"] and len(cmd) > 2:
            return self._shell(cmd[2])
        return ExecResult(exit_code=0, stdout="ok\n", stderr="")

    def _compose(self, args: list[str]) -> ExecResult:
        if args[:1] == ["ps"] and "--services" in args:
            return ExecResult(exit_code=0, stdout="".join(f"{name}\n" for name in self.compose_services), stderr="")
        if args[:1] == ["config"]:
            services = {
                name: ({"build": {"context": posixpath.join(self._workdir, ctx)}} if ctx is not None else {})
                for name, ctx in self.compose_services.items()
            }
            return ExecResult(exit_code=0, stdout=json.dumps({"name": "lab", "services": services}), stderr="")
        if args[:1] == ["exec"]:
            rest = list(args[1:])
            while rest and rest[0].startswith("-"):
                rest = rest[1:]
            service, inner = rest[0], rest[1:]
            if service not in self.compose_services:
                return ExecResult(exit_code=1, stdout="", stderr=f'service "{service}" is not running\n')
            if inner[:3] == ["python", "-m", "pytest"]:
                return ExecResult(exit_code=self.tests_exit_code, stdout=self.tests_output, stderr="")
            return ExecResult(exit_code=0, stdout="ok\n", stderr="")
        return ExecResult(exit_code=0, stdout="ok\n", stderr="")

    def _shell(self, command: str) -> ExecResult:
        """A few commands are emulated over the in-memory files; the rest just succeed."""
        words = command.split()
        if words[:3] == ["python", "-m", "pytest"]:
            return ExecResult(exit_code=0, stdout=self.tests_output, stderr="")
        if words[:1] in (["python"], ["python3"]) and len(words) >= 2 and words[1].endswith(".py"):
            rel = self._rel(words[1])
            if rel not in self.files:
                return ExecResult(
                    exit_code=2, stdout="", stderr=f"python: can't open file '{words[1]}': No such file or directory\n"
                )
            return ExecResult(exit_code=0, stdout=f"script {rel}: ok\n", stderr="")
        if words[:1] == ["exit"] and len(words) == 2 and words[1].isdigit():
            return ExecResult(exit_code=int(words[1]), stdout="", stderr="")
        return ExecResult(exit_code=0, stdout="ok\n", stderr="")

    def _grep(self, cmd: list[str]) -> ExecResult:
        """``find ROOT ( -name X ... ) -prune -o -type f -exec grep -nHE -m N -e PATTERN -- {} +``."""
        root = cmd[1]
        if any(part.startswith("--exclude-dir") for part in cmd):
            # Alpine sandboxes run BusyBox grep: GNU-only options fail there.
            return ExecResult(exit_code=2, stdout="", stderr="grep: unrecognized option\n")
        pattern = cmd[cmd.index("-e") + 1]
        regex = re.compile(pattern)
        lines: list[str] = []
        for path, content in sorted(self.files.items()):
            if root not in (".", "") and not path.startswith(root.rstrip("/") + "/") and path != root:
                continue
            for number, line in enumerate(content.splitlines(), start=1):
                if regex.search(line):
                    lines.append(f"./{path}:{number}:{line}")
        return ExecResult(exit_code=0 if lines else 1, stdout="\n".join(lines), stderr="")

    async def read_file(self, path: str, *, max_bytes: int) -> FileContent:
        self._enter("read_file")
        rel = self._rel(path)
        if rel not in self.files:
            raise SandboxRequestError(f"file not found: {rel}")
        content = self.files[rel]
        return FileContent(path=rel, content=content[:max_bytes], truncated=len(content) > max_bytes)

    async def list_files(self, path: str, *, depth: int) -> list[FileEntry]:
        self._enter("list_files")
        root = self._rel(path)
        prefix = "" if root == "." else root.rstrip("/") + "/"
        entries: dict[str, FileEntry] = {}
        for file_path, content in self.files.items():
            if not file_path.startswith(prefix):
                continue
            parts = file_path[len(prefix) :].split("/")
            for level in range(1, min(len(parts), depth) + 1):
                rel = prefix + "/".join(parts[:level])
                is_file = level == len(parts)
                entries.setdefault(
                    rel,
                    FileEntry(
                        path=posixpath.join(self._workdir, rel),
                        type="file" if is_file else "dir",
                        size=len(content.encode()) if is_file else None,
                    ),
                )
        return sorted(entries.values(), key=lambda e: e.path)

    async def write_file(self, path: str, content: str) -> WriteResult:
        self._enter("write_file")
        rel = self._rel(path)
        if rel in (".", "") or rel.startswith("..") or ".git" in rel.split("/"):
            raise SandboxRequestError(f"path is not writable: {rel}")
        if any(name.startswith(rel + "/") for name in self.files):
            raise SandboxRequestError(f"path is a directory: {rel}")
        created = rel not in self.files
        self.files[rel] = content
        return WriteResult(path=posixpath.join(self._workdir, rel), size_bytes=len(content.encode()), created=created)

    async def delete_path(self, path: str, *, recursive: bool) -> DeleteResult:
        self._enter("delete_path")
        rel = self._rel(path)
        if rel in (".", "") or rel.startswith("..") or ".git" in rel.split("/"):
            raise SandboxRequestError(f"path is not deletable: {rel}")
        full = posixpath.join(self._workdir, rel)
        if rel in self.files:
            del self.files[rel]
            return DeleteResult(path=full, type="file")
        nested = [name for name in self.files if name.startswith(rel + "/")]
        if not nested:
            raise SandboxRequestError(f"file not found: {rel}")
        if not recursive:
            raise SandboxRequestError(f"directory not empty: {rel}")
        for name in nested:
            del self.files[name]
        return DeleteResult(path=full, type="dir")

    async def http_request(
        self,
        *,
        method: str,
        path: str,
        headers: dict[str, str],
        json_body: Any | None,
        body: str | None,
        timeout_s: int,
    ) -> HttpResult:
        self._enter("http")
        payload = json_body
        if payload is None and body:
            try:
                payload = json.loads(body)
            except ValueError:
                payload = body
        status, response = self.app.handle(method, path, headers, payload)
        return HttpResult(
            status=status,
            headers={"content-type": "application/json"},
            body=json.dumps(response, ensure_ascii=False),
            elapsed_ms=3,
        )

    async def logs(self, *, tail: int) -> str:
        self._enter("logs")
        return "\n".join(self.app.log[-tail:])


class FakeSandboxClientFactory(SandboxClientFactory):
    """One synthetic app per gateway URL, so chat messages see the state left by earlier ones."""

    def __init__(self) -> None:
        self._apps: dict[str, SyntheticApp] = {}
        self.clients: list[FakeSandboxClient] = []

    def create(self, sandbox: SandboxRef, *, run_id: UUID) -> SandboxClient:
        url = sandbox.gateway_url
        leak = "clean" not in url
        app = self._apps.setdefault(url, SyntheticApp(leak_hash=leak))
        client = FakeSandboxClient(
            app=app,
            workdir=sandbox.workdir,
            unavailable="503 sandbox.not_ready" if "unavailable" in url else None,
            stopped=sandbox.status == "stopped",
        )
        self.clients.append(client)
        return client
