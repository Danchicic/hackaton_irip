"""Controlled failures on the local stack (spec 03, «Сбои и восстановление»).

Each case breaks one dependency on purpose, checks that the product reports a failure instead of a false
success, restores the dependency and checks that the data survived and that a retry is safe:

- corrupt ZIP: refused, no attempt is created;
- model unavailable (agents pointed at an unresolvable provider): the check ends ``failed`` with a notice for
  the student and no passed criterion; after recovery a teacher rerun checks the work for real;
- balance error (agents pointed at a stub provider that answers HTTP 402 like a provider with no money): same
  expectations; the provider check reports the 402 instead of «OK»;
- vector index unavailable (Qdrant stopped): a discipline rule is still saved and listed, and it is indexed
  after Qdrant returns;
- each AI detector unavailable in turn (spec 04, Д6): the work is still checked, the other detector stays up, the
  teacher sees the failure without a number; after recovery a rerun of the same attempt gives a percent without a
  new attempt or a changed grade.

The provider is never driven to a zero balance: the 402 comes from a local stub. Run against the e2e stand (compose.e2e.yaml), never the main one:

    docker compose -f docker-compose.yml -f compose.e2e.yaml up -d --build
    uv run --project agents python e2e/tools/check_failures.py

Seeded accounts (organizer-kit/seed.yaml) log in with password = login. Output: one JSON line per case (no secrets). Exit
code 1 if any case failed. The agents are restored to the configuration from .env at the end, also after an error.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
import uuid
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from api import BASE, COMPOSE, NETWORK

ROOT = Path(__file__).resolve().parents[2]
STUB = "skillproof-llm-stub"
STUB_IMAGE = (
    "mirror.gcr.io/library/python:3.14-slim@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e"
)
STUB_CODE = """
import http.server, json
class H(http.server.BaseHTTPRequestHandler):
    def _answer(self):
        body = json.dumps({"error": {"message": "Insufficient balance", "type": "insufficient_quota",
                                     "code": "insufficient_quota"}}).encode()
        self.send_response(402); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    do_GET = do_POST = _answer
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("0.0.0.0", 8000), H).serve_forever()
"""
CRITERIA = [
    "POST /register с новым email возвращает HTTP 201",
    "Повторная регистрация с тем же email возвращает HTTP 409",
]
ZIP = ROOT / "organizer-kit" / "files" / "users-api-correct.zip"


def compose(*args: str, env: dict[str, str] | None = None) -> None:
    subprocess.run(
        [*COMPOSE, *args], cwd=ROOT, check=True, capture_output=True, env={**os.environ, **(env or {})}
    )


def agents_with(base_url: str | None) -> None:
    """Recreates the agent API and worker with another provider URL (None: back to .env)."""
    env = {"OPENAI_BASE_URL": base_url} if base_url is not None else {}
    compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "agents", "agents-worker", env=env)


class Client:
    def __init__(self, login: str, password: str) -> None:
        self.http = httpx.Client(base_url=BASE, timeout=60)
        res = self.http.post("/api/auth/login", json={"login": login, "password": password})
        res.raise_for_status()
        self.http.headers["Authorization"] = f"Bearer {res.json()['access_token']}"

    def get(self, url: str, **params: str) -> Any:
        res = self.http.get(url, params=params)
        res.raise_for_status()
        return res.json()

    def post(self, url: str, body: dict[str, Any] | None = None) -> Any:
        res = self.http.post(url, json=body or {})
        if res.status_code >= 400:
            raise RuntimeError(f"POST {url}: {res.status_code} {res.text[:300]}")
        return res.json()

    def upload(self, kind: str, name: str, data: bytes) -> httpx.Response:
        return self.http.post("/api/files", data={"kind": kind}, files={"file": (name, data)})


def poll(fn: Callable[[], Any], timeout_s: float, every_s: float = 5) -> Any:
    deadline = time.monotonic() + timeout_s
    while True:
        value = fn()
        if value:
            return value
        if time.monotonic() > deadline:
            raise TimeoutError(f"no final state after {timeout_s:.0f}s")
        time.sleep(every_s)


def fresh_assignment(teacher: Client, title: str, fmt: str = "archive") -> tuple[str, str]:
    load = teacher.get("/api/teacher/teaching-load")
    discipline = next(d for d in load["disciplines"] if d["name"] == "Разработка веб-API")
    body = {
        "title": title,
        "discipline_id": discipline["id"],
        "group_id": discipline["groups"][0]["id"],
        "deadline_date": time.strftime("%Y-%m-%d", time.localtime(time.time() + 30 * 86400)),
        "submission_format": fmt,
        "feedback_mode": "auto",
    }
    aid = teacher.post("/api/teacher/assignments", body)["assignment_id"]
    for text in CRITERIA:
        teacher.post(f"/api/teacher/assignments/{aid}/draft/requirements", {"text": text})
    teacher.post(f"/api/teacher/assignments/{aid}/publish")
    return aid, discipline["id"]


def submit_zip(student: Client, aid: str) -> None:
    res = student.upload("project_archive", ZIP.name, ZIP.read_bytes())
    res.raise_for_status()
    student.post(f"/api/student/assignments/{aid}/submissions", {"file_id": res.json()["id"]})


def settled(student: Client, aid: str) -> dict[str, Any] | None:
    sub = student.get(f"/api/student/assignments/{aid}/submission")
    return None if sub["status"] in {"deploying", "reviewing", "submitted"} else sub


def submission_id(teacher: Client, aid: str) -> str:
    rows = teacher.get(f"/api/teacher/assignments/{aid}/submissions")["items"]
    return next(r["submission_id"] for r in rows if r.get("submission_id"))


def statuses(teacher: Client, sid: str) -> dict[str, str | None]:
    card = teacher.get(f"/api/teacher/submissions/{sid}")
    return {r["text"]: r["status"] for r in card["requirements"]}


def model_failure_case(name: str, teacher: Client, student: Client, base_url: str, stamp: str) -> dict[str, Any]:
    aid, _ = fresh_assignment(teacher, f"Сбой: {name} {stamp}")
    agents_with(base_url)
    started = time.monotonic()
    submit_zip(student, aid)
    sub = poll(lambda: settled(student, aid), 15 * 60)
    sid = submission_id(teacher, aid)
    broken = statuses(teacher, sid)
    review = teacher.get(f"/api/teacher/submissions/{sid}")["review"]
    result: dict[str, Any] = {
        "case": name,
        "student_status": sub["status"],
        "student_notice": bool(sub.get("autocheck_notice")),
        "review_status": review and review.get("status"),
        "passed_while_broken": [t for t, s in broken.items() if s == "passed"],
        "seconds_to_failure": round(time.monotonic() - started),
    }
    if name == "balance_402":
        probe = subprocess.run(
            [*COMPOSE, "exec", "-T", "agents", "skillproof-agents", "check-provider"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        result["provider_check_exit"] = probe.returncode
        result["provider_check_mentions_402"] = "402" in probe.stdout + probe.stderr
    agents_with(None)
    failed_run = review and review.get("id")
    teacher.post(f"/api/teacher/submissions/{sid}/review/rerun")
    second = teacher.http.post(f"/api/teacher/submissions/{sid}/review/rerun")  # a double click
    result["second_rerun_http"] = second.status_code

    def rechecked() -> dict[str, str | None] | None:
        run = teacher.get(f"/api/teacher/submissions/{sid}")["review"]
        fresh = run and run["id"] != failed_run and run["status"] in {"completed", "partial", "failed"}
        return statuses(teacher, sid) if fresh else None

    recovered = poll(rechecked, 15 * 60)
    attempts = teacher.get(f"/api/teacher/submissions/{sid}")["attempts_count"]
    result.update(after_recovery=recovered, attempts=attempts)
    result["ok"] = (
        not result["passed_while_broken"]
        and result["student_notice"]
        and all(s == "passed" for s in recovered.values())
        and attempts == 1
        and (name != "balance_402" or (result["provider_check_exit"] != 0 and result["provider_check_mentions_402"]))
    )
    return result


def corrupt_zip_case(teacher: Client, student: Client, stamp: str) -> dict[str, Any]:
    aid, _ = fresh_assignment(teacher, f"Сбой: повреждённый ZIP {stamp}")
    good = io.BytesIO()
    with zipfile.ZipFile(good, "w") as zf:
        zf.writestr("app/main.py", "print('hello')\n" * 50)
    broken = good.getvalue()[: len(good.getvalue()) // 2]  # cut in the middle: no central directory
    upload = student.upload("project_archive", "broken.zip", broken)
    submit_http = None
    if upload.status_code < 400:
        res = student.http.post(f"/api/student/assignments/{aid}/submissions", json={"file_id": upload.json()["id"]})
        submit_http = res.status_code
    after = student.http.get(f"/api/student/assignments/{aid}/submission").status_code
    refused = upload.status_code >= 400 or (submit_http is not None and submit_http >= 400)
    return {
        "case": "corrupt_zip",
        "upload_http": upload.status_code,
        "submit_http": submit_http,
        "submission_http_after": after,
        "ok": refused and after == 404,
    }


DETECTOR_FINAL = {
    "done",
    "partial",
    "insufficient_data",
    "unsupported_language",
    "not_applicable",
    "disabled",
    "failed",
}
REPO = "https://github.com/Danchicic/eye_warmup_reminder_bot"


def healthy(service: str) -> bool:
    out = subprocess.run(
        [*COMPOSE, "ps", "--format", "{{.Health}}", service], cwd=ROOT, capture_output=True, text=True
    )
    return out.stdout.strip() == "healthy"


def detector_case(kind: str, teacher: Client, student: Client, stamp: str) -> dict[str, Any]:
    """Д6: one detector is down. The requirement check and the other detector keep working, the teacher sees the
    failure without a number; after recovery a rerun of the same attempt gives a percent, no duplicate attempt and
    no change of the grade."""
    down, other = ("detector-text", "detector-code") if kind == "text" else ("detector-code", "detector-text")
    aid, _ = fresh_assignment(teacher, f"Сбой: {down} {stamp}", "file" if kind == "text" else "github")
    compose("stop", down)
    try:
        if kind == "text":
            report = ROOT / "organizer-kit" / "files" / "report-generated.txt"
            res = student.upload("submission", report.name, report.read_bytes())
            res.raise_for_status()
            student.post(f"/api/student/assignments/{aid}/submissions", {"file_id": res.json()["id"]})
        else:
            student.post(f"/api/student/assignments/{aid}/submissions", {"repo_url": REPO})
        sub = poll(lambda: settled(student, aid), 15 * 60)
        sid = submission_id(teacher, aid)
        checked = statuses(teacher, sid)

        def stuck() -> dict[str, Any] | None:
            det = teacher.get(f"/api/teacher/submissions/{sid}")["ai_detection"]
            return det if det["status"] in {"failed", "pending"} and det.get("reason") else None

        broken = poll(stuck, 10 * 60, 10)
        other_ok = healthy(other)
        teacher.http.put(f"/api/teacher/submissions/{sid}/grade", json={"value": 4, "comment": "оценка до сбоя"})
    finally:
        compose("up", "-d", "--wait", down)
    rerun = teacher.http.post(f"/api/teacher/submissions/{sid}/ai-detection/rerun")

    def recovered() -> dict[str, Any] | None:
        det = teacher.get(f"/api/teacher/submissions/{sid}")["ai_detection"]
        return det if det["status"] in DETECTOR_FINAL and det["status"] != "failed" else None

    after = poll(recovered, 10 * 60, 10)
    card = teacher.get(f"/api/teacher/submissions/{sid}")
    result = {
        "case": f"detector_{kind}_unavailable",
        "review_while_down": sub["status"],
        "requirements_checked_while_down": sorted({str(v) for v in checked.values()}),
        "status_while_down": broken["status"],
        "percent_while_down": broken["percent"],
        "reason_while_down": bool(broken.get("reason")),
        "other_detector_healthy": other_ok,
        "rerun_http": rerun.status_code,
        "status_after": after["status"],
        "percent_after": after["percent"],
        "attempts": card["attempts_count"],
        "grade_after": card["grade"] and card["grade"]["value"],
    }
    result["ok"] = (
        sub["status"] == "checked"
        and broken["percent"] is None
        and other_ok
        and after["status"] in {"done", "partial"}
        and after["percent"] is not None
        and card["attempts_count"] == 1
        and result["grade_after"] == 4
    )
    return result


def agents_sql(query: str) -> str:
    """Read-only check in the agents database; values in the query are validated UUIDs."""
    out = subprocess.run(
        [*COMPOSE, "exec", "-T", "agents-postgres", "psql", "-U", "agents", "-d", "agents", "-tAc", query],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return out.stdout.strip()


def index_case(teacher: Client, stamp: str) -> dict[str, Any]:
    load = teacher.get("/api/teacher/teaching-load")
    discipline = next(d for d in load["disciplines"] if d["name"] == "Разработка веб-API")["id"]
    text = f"Проверка сбоя индекса {stamp}: ответы об ошибках возвращают JSON с полем error"
    compose("stop", "qdrant")
    try:
        res = teacher.http.post("/api/teacher/memory", json={"discipline_id": discipline, "text": text})
        listed = any(r["text"] == text for r in teacher.get("/api/teacher/memory", discipline_id=discipline)["items"])
        rule_id = str(uuid.UUID(res.json()["id"])) if res.status_code < 400 else None
        indexed_down = agents_sql(
            f"select coalesce(indexed_version, 0) from teacher_memory_rules where id = '{rule_id}'"  # noqa: S608 - rule_id is a parsed UUID
        )
    finally:
        compose("start", "qdrant")
    started = time.monotonic()
    indexed = poll(
        lambda: agents_sql(f"select indexed_version = version from teacher_memory_rules where id = '{rule_id}'") == "t",  # noqa: S608
        5 * 60,
        10,
    )
    teacher.http.request("DELETE", f"/api/teacher/memory/{rule_id}", params={"discipline_id": discipline})
    return {
        "case": "index_unavailable",
        "create_http": res.status_code,
        "listed_while_down": listed,
        "indexed_while_down": indexed_down != "0",
        "indexed_after_s": round(time.monotonic() - started),
        "ok": res.status_code == 201 and listed and indexed_down == "0" and bool(indexed),
    }


def main() -> int:
    stamp = time.strftime("%H%M%S")
    teacher = Client("teacher", "teacher")
    student = Client("student2", "student2")
    results: list[dict[str, Any]] = []
    subprocess.run(["docker", "rm", "-f", STUB], capture_output=True)
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            STUB,
            "--network",
            NETWORK,
            STUB_IMAGE,
            "python",
            "-c",
            STUB_CODE,
        ],
        check=True,
        capture_output=True,
    )
    try:
        cases: list[Callable[[], dict[str, Any]]] = [
            lambda: corrupt_zip_case(teacher, student, stamp),
            lambda: model_failure_case("model_unavailable", teacher, student, "http://llm-down.invalid/v1", stamp),
            lambda: model_failure_case("balance_402", teacher, student, f"http://{STUB}:8000/v1", stamp),
            lambda: index_case(teacher, stamp),
            lambda: detector_case("text", teacher, student, stamp),
            lambda: detector_case("code", teacher, student, stamp),
        ]
        for case in cases:
            try:
                result = case()
            except Exception as exc:  # noqa: BLE001 - one broken case must not hide the others
                result = {
                    "case": getattr(case, "__name__", "case"),
                    "ok": False,
                    "error": type(exc).__name__,
                    "detail": str(exc)[:300],
                }
            results.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)  # noqa: T201
    finally:
        agents_with(None)
        compose("start", "qdrant")
        compose("up", "-d", "detector-code", "detector-text")
        subprocess.run(["docker", "rm", "-f", STUB], capture_output=True)
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
