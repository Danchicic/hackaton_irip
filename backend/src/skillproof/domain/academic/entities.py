import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from skillproof.domain.common.ids import new_id


@dataclass(eq=False, kw_only=True)
class Institute:
    code: str
    name: str
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class Course:
    institute_id: uuid.UUID
    number: int
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class Group:
    course_id: uuid.UUID
    name: str
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class Discipline:
    name: str
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class Semester:
    name: str
    starts_on: date
    ends_on: date
    is_current: bool = False
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class TeachingLoad:
    teacher_id: uuid.UUID
    discipline_id: uuid.UUID
    group_id: uuid.UUID
    semester_id: uuid.UUID
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None
