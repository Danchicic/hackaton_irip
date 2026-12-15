import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from skillproof.application.dto.common import FileInfo, GroupWithCount, NamedRef, SemesterInfo
from skillproof.domain.assignments.entities import (
    AssignmentStatus,
    FeedbackMode,
    LockableField,
    QuestionKind,
    ScenarioStatus,
    SubmissionFormat,
    UpdatedBy,
)


@dataclass(frozen=True, slots=True)
class AssignmentListFilter:
    teacher_id: uuid.UUID
    q: str | None = None
    status: AssignmentStatus | None = None
    discipline_id: uuid.UUID | None = None
    group_ids: list[uuid.UUID] = field(default_factory=list)
    sort: str = "created_at"
    order: str = "desc"
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True, slots=True)
class TeacherAssignmentRow:
    id: uuid.UUID
    title: str
    group: NamedRef
    discipline: NamedRef
    created_at: datetime
    deadline_at: datetime
    deadline_date: date
    submitted_count: int
    total_students: int
    status: AssignmentStatus


@dataclass(frozen=True, slots=True)
class TeacherAssignmentPage:
    items: list[TeacherAssignmentRow]
    total: int
    semester: SemesterInfo | None


@dataclass(frozen=True, slots=True)
class StatusOption:
    value: AssignmentStatus
    label: str


@dataclass(frozen=True, slots=True)
class CourseNode:
    id: uuid.UUID
    number: int
    groups: list[NamedRef]


@dataclass(frozen=True, slots=True)
class InstituteNode:
    id: uuid.UUID
    code: str
    name: str
    courses: list[CourseNode]


@dataclass(frozen=True, slots=True)
class TeacherFilters:
    statuses: list[StatusOption]
    disciplines: list[NamedRef]
    institutes: list[InstituteNode]


@dataclass(frozen=True, slots=True)
class DisciplineWithGroups:
    id: uuid.UUID
    name: str
    groups: list[GroupWithCount]


@dataclass(frozen=True, slots=True)
class TeachingLoadDTO:
    semester: SemesterInfo | None
    disciplines: list[DisciplineWithGroups]


@dataclass(frozen=True, slots=True)
class RequirementSourceDTO:
    kind: str
    label: str | None = None
    ref: str | None = None


@dataclass(frozen=True, slots=True)
class RequirementDTO:
    id: uuid.UUID
    position: int
    text: str
    check_hint: str | None
    sources: list[RequirementSourceDTO]
    updated_by: UpdatedBy
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class QuestionDTO:
    id: uuid.UUID
    kind: QuestionKind
    position: int
    text: str
    options: list[str] | None
    correct_option: int | None
    reference_answer: str | None


@dataclass(frozen=True, slots=True)
class ScenarioDTO:
    id: uuid.UUID
    title: str
    conditions: str
    steps: list[str]
    expected: str
    evidence_ids: list[str]
    status: ScenarioStatus
    created_at: datetime


@dataclass(frozen=True, slots=True)
class AssignmentDraftDTO:
    assignment_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    is_published: bool
    title: str
    discipline: NamedRef
    group: GroupWithCount
    deadline_at: datetime
    deadline_date: date
    submission_format: SubmissionFormat
    methodology: FileInfo | None
    template: FileInfo | None
    open_pool_visible: bool
    feedback_mode: FeedbackMode
    requirements: list[RequirementDTO]
    questions: list[QuestionDTO]
    scenarios: list[ScenarioDTO]
    chat_id: uuid.UUID | None
    locked_fields: list[LockableField]
    updated_at: datetime


@dataclass(frozen=True, slots=True)
class AssignmentCounters:
    submitted: int
    total_students: int
    awaiting_grade: int
    graded: int


@dataclass(frozen=True, slots=True)
class TeacherAssignmentDetail:
    id: uuid.UUID
    title: str
    discipline: NamedRef
    group: GroupWithCount
    deadline_at: datetime
    deadline_date: date
    submission_format: SubmissionFormat
    status: AssignmentStatus
    version_number: int
    has_draft: bool
    open_pool_visible: bool
    feedback_mode: FeedbackMode
    methodology: FileInfo | None
    template: FileInfo | None
    counters: AssignmentCounters
    version_id: uuid.UUID | None = None
    requirements: list[RequirementDTO] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class PublishResultDTO:
    assignment_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    published_at: datetime


@dataclass(frozen=True, slots=True)
class DraftSaveResultDTO:
    assignment_id: uuid.UUID
    published: PublishResultDTO | None
    draft: AssignmentDraftDTO | None


# --- inputs of the draft use cases -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CreateAssignmentInput:
    title: str
    discipline_id: uuid.UUID
    group_id: uuid.UUID
    deadline_date: date
    submission_format: SubmissionFormat
    methodology_file_id: uuid.UUID | None
    template_file_id: uuid.UUID | None = None
    feedback_mode: FeedbackMode = FeedbackMode.MANUAL


@dataclass(frozen=True, slots=True)
class RequirementInput:
    text: str
    check_hint: str | None = None
    id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class QuestionInput:
    kind: QuestionKind
    text: str
    options: list[str] | None = None
    correct_option: int | None = None
    reference_answer: str | None = None
    id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class ReplaceDraftInput:
    title: str
    discipline_id: uuid.UUID
    group_id: uuid.UUID
    deadline_date: date
    submission_format: SubmissionFormat
    methodology_file_id: uuid.UUID | None
    open_pool_visible: bool
    requirements: list[RequirementInput]
    questions: list[QuestionInput]
    publish: bool
    template_file_id: uuid.UUID | None = None
    feedback_mode: FeedbackMode = FeedbackMode.MANUAL


@dataclass(frozen=True, slots=True)
class PatchDraftInput:
    """Partial update of the wizard step 1 fields; ``provided`` lists the fields sent by the client."""

    provided: frozenset[str]
    title: str | None = None
    discipline_id: uuid.UUID | None = None
    group_id: uuid.UUID | None = None
    deadline_date: date | None = None
    submission_format: SubmissionFormat | None = None
    methodology_file_id: uuid.UUID | None = None
    template_file_id: uuid.UUID | None = None
    open_pool_visible: bool | None = None
    feedback_mode: FeedbackMode | None = None


@dataclass(frozen=True, slots=True)
class PatchRequirementInput:
    provided: frozenset[str]
    text: str | None = None
    check_hint: str | None = None


@dataclass(frozen=True, slots=True)
class PatchQuestionInput:
    provided: frozenset[str]
    text: str | None = None
    options: list[str] | None = None
    correct_option: int | None = None
    reference_answer: str | None = None
