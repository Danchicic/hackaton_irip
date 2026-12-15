import uuid
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class NamedRef:
    id: uuid.UUID
    name: str


@dataclass(frozen=True, slots=True)
class GroupWithCount:
    id: uuid.UUID
    name: str
    students_count: int


@dataclass(frozen=True, slots=True)
class SemesterInfo:
    id: uuid.UUID
    name: str
    starts_on: date
    ends_on: date


@dataclass(frozen=True, slots=True)
class FileInfo:
    id: uuid.UUID
    original_name: str
    content_type: str
    size_bytes: int
    page_count: int | None
    sha256: str = ""


@dataclass(frozen=True, slots=True)
class PersonRef:
    id: uuid.UUID
    full_name: str
    short_name: str
