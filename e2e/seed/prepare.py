"""Create isolated synthetic accounts, disciplines and a group for one e2e run.

Usage:  python3 e2e/seed/prepare.py [--run RUN_ID]
Writes e2e/.runs/<RUN_ID>.json with logins/passwords and imports the structure into the e2e stand
(compose.e2e.yaml, never the main stand) through `skillproof import` (idempotent). Nothing else in the database is touched.
Assignments, submissions and rules are NOT created here: the stories create them in the UI.
"""

import argparse
import os
import secrets
import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STUDENTS = ["s2", "s2f", "s4a", "s4b", "s4c", "s4d", "s5", "s3a", "s3b", "s3c"]


def build(run: str, password: str) -> dict:
    group = f"E2E-{run}"
    d_main = f"E2E Разработка API {run}"
    d_other = f"E2E Контрольная дисциплина {run}"
    teacher, teacher2 = f"e2e_t1_{run}", f"e2e_t2_{run}"
    users = [
        {"login": teacher, "role": "teacher", "full_name": f"Тестовый Преподаватель Первый {run}",
         "short_name": "Преподаватель 1", "password": password},
        {"login": teacher2, "role": "teacher", "full_name": f"Тестовый Преподаватель Второй {run}",
         "short_name": "Преподаватель 2", "password": password},
    ]
    students = {}
    for key in STUDENTS:
        login = f"e2e_{key}_{run}"
        students[key] = login
        users.append({"login": login, "role": "student", "group": group,
                      "full_name": f"Студент {key.upper()} {run}", "short_name": f"Студент {key.upper()}",
                      "password": password})
    seed = {
        "institutes": [{"code": "E2E", "name": "Институт синтетических данных",
                        "courses": [{"number": 2, "groups": [group]}]}],
        "disciplines": [d_main, d_other],
        "semesters": [{"name": "Осенний семестр", "starts_on": "2026-09-01", "ends_on": "2027-01-31",
                       "current": True}],
        "users": users,
        "teaching_load": [
            {"teacher": teacher, "discipline": d_main, "groups": [group]},
            {"teacher": teacher, "discipline": d_other, "groups": [group]},
            # The second teacher teaches the same discipline: rules of teacher 1 must stay invisible to them.
            {"teacher": teacher2, "discipline": d_main, "groups": [group]},
        ],
    }
    meta = {"run": run, "password": password, "group": group, "discipline_main": d_main,
            "discipline_other": d_other, "teacher": teacher, "teacher2": teacher2, "students": students}
    return seed, meta


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default=time.strftime("%m%d%H%M"))
    args = parser.parse_args()
    # A fresh password per run (never the one from examples): taken from E2E_PASSWORD, which global-setup
    # generates once for all runs of one Playwright invocation; it is stored only in the gitignored run file.
    password = os.environ.get("E2E_PASSWORD") or secrets.token_urlsafe(12)
    seed, meta = build(args.run, password)
    runs = ROOT / "e2e" / ".runs"
    runs.mkdir(exist_ok=True)
    yaml_path = runs / f"{args.run}.seed.yaml"
    # JSON is valid YAML: no extra dependency needed.
    yaml_path.write_text(json.dumps(seed, ensure_ascii=False, indent=1), encoding="utf-8")
    compose = ["docker", "compose", "-f", "docker-compose.yml", "-f", "compose.e2e.yaml"]
    subprocess.run([*compose, "cp", str(yaml_path), "api:/tmp/e2e-seed.yaml"], cwd=ROOT, check=True)
    subprocess.run([*compose, "exec", "-T", "api", "skillproof", "import", "--file", "/tmp/e2e-seed.yaml",
                    "--skip-memory"], cwd=ROOT, check=True)
    (runs / f"{args.run}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in meta.items() if k != "password"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
