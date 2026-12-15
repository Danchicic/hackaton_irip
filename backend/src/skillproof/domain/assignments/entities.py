import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from skillproof.domain.common.ids import new_id


class SubmissionFormat(StrEnum):
    GITHUB = "github"
    ARCHIVE = "archive"  # ZIP of the project uploaded from disk; deployed like a repository
    FILE = "file"

    @property
    def is_code(self) -> bool:
        """The work is a runnable project: it goes through the pipeline and gets a sandbox."""
        return self is not SubmissionFormat.FILE


class VersionStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    SUPERSEDED = "superseded"


class FeedbackMode(StrEnum):
    MANUAL = "manual"
    AUTO = "auto"


class QuestionKind(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class UpdatedBy(StrEnum):
    TEACHER = "teacher"
    AGENT = "agent"


class RequirementSourceKind(StrEnum):
    METHODOLOGY = "methodology"
    MEMORY = "memory"
    CHAT = "chat"
    MANUAL = "manual"
    PROFILE = "profile"  # inferred teacher preference, ref "preference:<id>@<version>"


class ScenarioStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"


class AssignmentStatus(StrEnum):
    """Computed status for the teacher's list (section 4.6)."""

    OPEN = "open"
    REVIEWING = "reviewing"
    DONE = "done"


class LockableField(StrEnum):
    DISCIPLINE = "discipline_id"
    GROUP = "group_id"
    SUBMISSION_FORMAT = "submission_format"


@dataclass(eq=False, kw_only=True)
class Assignment:
    teacher_id: uuid.UUID
    discipline_id: uuid.UUID
    group_id: uuid.UUID
    semester_id: uuid.UUID
    published_version_id: uuid.UUID | None = None
    draft_version_id: uuid.UUID | None = None
    deleted_at: datetime | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def is_published(self) -> bool:
        return self.published_version_id is not None


@dataclass(eq=False, kw_only=True)
class AssignmentVersion:
    assignment_id: uuid.UUID
    number: int
    title: str
    deadline_at: datetime
    submission_format: SubmissionFormat
    status: VersionStatus = VersionStatus.DRAFT
    methodology_file_id: uuid.UUID | None = None
    template_file_id: uuid.UUID | None = None  # starter code (ZIP) excluded when comparing submissions
    open_pool_visible: bool = True
    feedback_mode: FeedbackMode = FeedbackMode.MANUAL
    published_at: datetime | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class Requirement:
    version_id: uuid.UUID
    position: int
    text: str
    check_hint: str | None = None
    sources: list[dict[str, Any]] = field(default_factory=list)
    updated_by: UpdatedBy = UpdatedBy.TEACHER
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class Question:
    version_id: uuid.UUID
    kind: QuestionKind
    position: int
    text: str
    options: list[str] | None = None
    correct_option: int | None = None
    reference_answer: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class CheckScenario:
    version_id: uuid.UUID
    title: str
    conditions: str
    steps: list[str]
    expected: str
    evidence_ids: list[str] = field(default_factory=list)
    status: ScenarioStatus = ScenarioStatus.DRAFT
    source_chat_id: uuid.UUID | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None
