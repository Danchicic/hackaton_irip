import uuid
from dataclasses import dataclass

from skillproof.domain.common.files import FileKind


@dataclass(frozen=True, slots=True)
class FileLimit:
    kind: FileKind
    content_types: list[str]
    extensions: list[str]
    max_size_bytes: int


@dataclass(frozen=True, slots=True)
class UploadedFileDTO:
    id: uuid.UUID
    kind: FileKind
    original_name: str
    content_type: str
    size_bytes: int
    page_count: int | None
