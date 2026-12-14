import uuid

from skillproof.domain.common.files import FileKind
from skillproof.presentation.api.schemas.base import Schema


class FileLimit(Schema):
    kind: FileKind
    content_types: list[str]
    extensions: list[str]
    max_size_bytes: int


class FileLimits(Schema):
    items: list[FileLimit]


class UploadedFile(Schema):
    id: uuid.UUID
    kind: FileKind
    original_name: str
    content_type: str
    size_bytes: int
    page_count: int | None
