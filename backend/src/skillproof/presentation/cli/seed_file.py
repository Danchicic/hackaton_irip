"""YAML seed file → ``SeedData`` (format: the ``structure`` section of ``organizer-kit/seed.yaml``)."""

from datetime import date
from pathlib import Path
from typing import Any

import yaml

from skillproof.application.academic.seed import (
    SeedCourse,
    SeedData,
    SeedInstitute,
    SeedLoad,
    SeedMemoryRule,
    SeedSemester,
    SeedUser,
)
from skillproof.domain.identity.entities import Role


def _date(value: Any) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def load_seed(path: Path) -> SeedData:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return parse_seed(raw)


def parse_seed(raw: dict[str, Any]) -> SeedData:
    return SeedData(
        institutes=[
            SeedInstitute(
                code=str(i["code"]),
                name=str(i["name"]),
                courses=[
                    SeedCourse(number=int(c["number"]), groups=[str(g) for g in c.get("groups") or []])
                    for c in i.get("courses") or []
                ],
            )
            for i in raw.get("institutes") or []
        ],
        disciplines=[str(d) for d in raw.get("disciplines") or []],
        semesters=[
            SeedSemester(
                name=str(s["name"]),
                starts_on=_date(s["starts_on"]),
                ends_on=_date(s["ends_on"]),
                current=bool(s.get("current", False)),
            )
            for s in raw.get("semesters") or []
        ],
        users=[
            SeedUser(
                login=str(u["login"]),
                full_name=str(u["full_name"]),
                short_name=str(u.get("short_name") or u["full_name"]),
                role=Role(str(u["role"])),
                password=str(u["password"]) if u.get("password") is not None else None,
                group=str(u["group"]) if u.get("group") else None,
            )
            for u in raw.get("users") or []
        ],
        teaching_load=[
            SeedLoad(
                teacher=str(load["teacher"]),
                discipline=str(load["discipline"]),
                groups=[str(g) for g in load.get("groups") or []],
                semester=str(load["semester"]) if load.get("semester") else None,
            )
            for load in raw.get("teaching_load") or []
        ],
        memory_rules=[
            SeedMemoryRule(teacher=str(m["teacher"]), discipline=str(m["discipline"]), text=str(m["text"]))
            for m in raw.get("memory_rules") or []
        ],
    )
