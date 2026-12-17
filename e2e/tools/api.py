"""Small API client for smoke checks of the e2e stand (not a substitute for the browser stories).

The e2e checks never touch the main stand: they run against the separate compose project of compose.e2e.yaml.
"""

import io
import json
import os
import time
import zipfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
BASE = os.environ.get("SKILLPROOF_URL", "http://localhost:8090")
# `docker compose` of the e2e stand; run with cwd=ROOT.
COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "compose.e2e.yaml"]
# Compose network of the e2e stand (project name from compose.e2e.yaml).
NETWORK = "skillproof-e2e_default"


class Api:
    def __init__(self, login: str, password: str) -> None:
        self.c = httpx.Client(base_url=BASE, timeout=60)
        r = self.c.post("/api/auth/login", json={"login": login, "password": password})
        r.raise_for_status()
        self.c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    def get(self, path: str, **kw):
        r = self.c.get(path, **kw)
        r.raise_for_status()
        return r.json()

    def post(self, path: str, body=None, **kw):
        r = self.c.post(path, json=body, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code} {r.text}")
        return r.json() if r.content else None

    def patch(self, path: str, body):
        r = self.c.patch(path, json=body)
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code} {r.text}")
        return r.json() if r.content else None

    def upload(self, kind: str, path: Path | str, data: bytes | None = None, name: str | None = None):
        data = data if data is not None else Path(path).read_bytes()
        r = self.c.post("/api/files", data={"kind": kind}, files={"file": (name or Path(path).name, data)})
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code} {r.text}")
        return r.json()


FIXED_DATE = (2026, 1, 1, 0, 0, 0)


def zip_dir(directory: Path, root_folder: str | None = None) -> bytes:
    """Deterministic archive: fixed timestamps and modes, so rebuilding unchanged fixtures gives the same bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(directory.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.name != ".DS_Store":
                rel = path.relative_to(directory).as_posix()
                info = zipfile.ZipInfo(f"{root_folder}/{rel}" if root_folder else rel, date_time=FIXED_DATE)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, path.read_bytes())
    return buf.getvalue()


def run_meta(run: str) -> dict:
    return json.loads((ROOT / "e2e" / ".runs" / f"{run}.json").read_text())


def wait(fn, timeout: float = 600, every: float = 3):
    deadline = time.monotonic() + timeout
    while True:
        value = fn()
        if value:
            return value
        if time.monotonic() > deadline:
            raise TimeoutError
        time.sleep(every)
