import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from skillproof.domain.common.ids import new_id


class FileKind(StrEnum):
    METHODOLOGY = "methodology"
    SUBMISSION = "submission"
    SUBMISSION_ARCHIVE = "submission_archive"  # project snapshot made by the server (git archive / normalized ZIP)
    PROJECT_ARCHIVE = "project_archive"  # ZIP of a project uploaded by a student from disk
    TEMPLATE = "template"  # teacher's starter code (ZIP), excluded when comparing submissions
    PIPELINE_LOG = "pipeline_log"


@dataclass(eq=False, kw_only=True)
class StoredFile:
    bucket: str
    object_key: str
    original_name: str
    content_type: str
    size_bytes: int
    sha256: str
    kind: FileKind
    uploaded_by: uuid.UUID | None
    page_count: int | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None
