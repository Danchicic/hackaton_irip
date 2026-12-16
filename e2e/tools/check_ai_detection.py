"""Organizer check of the AI-generation percentage (spec 04, Д1–Д3) on a running stack.

Submits works through the public /api as seeded organizer students, waits for the teacher card to show the
detection result, downloads the exact prepared input (GET …/ai-detection/input) and compares the service
result with the independent reference computation (``e2e/tools/ai_reference.py``).

    SKILLPROOF_TEACHER_PASSWORD=… SKILLPROOF_STUDENT_PASSWORD=… \\
      uv run --project agents python e2e/tools/check_ai_detection.py \\
        --github student7=https://github.com/<owner>/<repo> \\
        --file student8=organizer-kit/files/report-generated.txt

Each ``--github``/``--file`` pair is LOGIN=SOURCE; one student holds one attempt per assignment (a new
submission is a new attempt of the same work). Output: one JSON line per work, no secrets.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
GITHUB_TITLE = "Практика 3. Проект на GitHub"
FILE_TITLE = "Практика 2. Время отклика веб-сервиса (отчёт)"
FINAL = {"done", "partial", "insufficient_data", "unsupported_language", "not_applicable", "disabled", "failed"}


class Client:
    def __init__(self, base: str, login: str, password: str) -> None:
        self.http = httpx.Client(base_url=base, timeout=60)
        res = self.http.post("/api/auth/login", json={"login": login, "password": password})
        res.raise_for_status()
        self.http.headers["Authorization"] = f"Bearer {res.json()['access_token']}"

    def get(self, url: str) -> dict:
        res = self.http.get(url)
        res.raise_for_status()
        return res.json()

    def post(self, url: str, body: dict) -> dict:
        res = self.http.post(url, json=body)
        if res.status_code >= 400:
            raise RuntimeError(f"POST {url}: {res.status_code} {res.text[:300]}")
        return res.json()


def assignment_id(teacher: Client, title: str) -> str:
    for row in teacher.get("/api/teacher/assignments")["items"]:
        if row["title"] == title:
            return row["id"]
    raise SystemExit(f"no assignment «{title}»: run ./start.sh first")


def submit(
    base: str, login: str, password: str, aid: str, *, repo: str | None = None, file: Path | None = None
) -> None:
    student = Client(base, login, password)
    body: dict = {"comment": "organizer check"}
    if repo:
        body["repo_url"] = repo
    else:
        assert file is not None
        with file.open("rb") as fh:
            res = student.http.post("/api/files", data={"kind": "submission"}, files={"file": (file.name, fh)})
        res.raise_for_status()
        body["file_id"] = res.json()["id"]
    student.post(f"/api/student/assignments/{aid}/submissions", body)


def submission_of(teacher: Client, aid: str, student_id: str) -> str:
    rows = teacher.get(f"/api/teacher/assignments/{aid}/submissions")["items"]
    for row in rows:
        if row.get("submission_id") and row["student"]["id"] == student_id:
            return row["submission_id"]
    raise SystemExit(f"no submission of {student_id} in {aid}")


def wait_detection(teacher: Client, sid: str, attempt_before: str | None, timeout_s: int) -> dict:
    deadline = time.monotonic() + timeout_s
    while True:
        card = teacher.get(f"/api/teacher/submissions/{sid}")
        det = card["ai_detection"]
        if card["attempt"]["id"] != attempt_before and det["status"] in FINAL:
            return card
        if time.monotonic() > deadline:
            raise SystemExit(f"detection of {sid} still {det['status']} after {timeout_s}s")
        time.sleep(10)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=os.environ.get("SKILLPROOF_URL", "http://localhost:8080"))
    parser.add_argument("--teacher", default="teacher")
    parser.add_argument("--github", action="append", default=[], metavar="LOGIN=URL")
    parser.add_argument("--file", action="append", default=[], metavar="LOGIN=PATH")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--out", type=Path, default=ROOT / "e2e" / ".evidence" / "ai-detection")
    args = parser.parse_args()
    tpw, spw = os.environ["SKILLPROOF_TEACHER_PASSWORD"], os.environ["SKILLPROOF_STUDENT_PASSWORD"]
    teacher = Client(args.base, args.teacher, tpw)
    args.out.mkdir(parents=True, exist_ok=True)
    jobs = [("github", GITHUB_TITLE, item) for item in args.github] + [("file", FILE_TITLE, item) for item in args.file]
    for fmt, title, item in jobs:
        login, source = item.split("=", 1)
        aid = assignment_id(teacher, title)
        student_id = Client(args.base, login, spw).get("/api/me")["id"]
        sid_before = None
        try:
            sid_before = submission_of(teacher, aid, student_id)
            before = teacher.get(f"/api/teacher/submissions/{sid_before}")["attempt"]["id"]
        except SystemExit:
            before = None
        started = time.monotonic()
        if fmt == "github":
            submit(args.base, login, spw, aid, repo=source)
        else:
            submit(args.base, login, spw, aid, file=(ROOT / source) if not Path(source).is_absolute() else Path(source))
        sid = sid_before or poll_submission(teacher, aid, student_id)
        card = wait_detection(teacher, sid, before, args.timeout)
        det = card["ai_detection"]
        result: dict = {"format": fmt, "source": source if fmt == "github" else Path(source).name,
                        "status": det["status"], "percent": det["percent"], "probability": det["probability"],
                        "model_id": det["model_id"], "revision": det["model_revision"],
                        "algorithm": det["algorithm_version"], "fingerprint": det["input_fingerprint"],
                        "commit_sha": det["commit_sha"], "coverage": det["coverage"], "reason": det["reason"],
                        "seconds": round(time.monotonic() - started)}
        if det["status"] in {"done", "partial"}:
            inp = teacher.get(f"/api/teacher/submissions/{sid}/ai-detection/input")
            path = args.out / f"{det['input_fingerprint'][:16]}.json"
            path.write_text(json.dumps(inp, ensure_ascii=False), encoding="utf-8")
            ref = subprocess.run(["uv", "run", "--script", str(ROOT / "e2e" / "tools" / "ai_reference.py"), str(path)],
                                 check=True, capture_output=True, text=True).stdout.strip().splitlines()[-1]
            ref_json = json.loads(ref)
            result["reference"] = {k: ref_json[k] for k in ("probability", "percent") if k in ref_json}
            result["matches_reference"] = (ref_json["percent"] == det["percent"]
                                           and abs(ref_json["probability"] - det["probability"]) < 1e-4)
        print(json.dumps(result, ensure_ascii=False), flush=True)  # noqa: T201


def poll_submission(teacher: Client, aid: str, student_id: str) -> str:
    for _ in range(30):
        try:
            return submission_of(teacher, aid, student_id)
        except SystemExit:
            time.sleep(2)
    raise SystemExit(f"submission of {student_id} did not appear")


if __name__ == "__main__":
    sys.exit(main())
