import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from skillproof.application.dto.common import FileInfo, NamedRef, PersonRef
from skillproof.application.dto.detection import AiDetectionDTO
from skillproof.domain.assignments.entities import QuestionKind, SubmissionFormat
from skillproof.domain.reviews.entities import RequirementResultStatus, RunStatus, SimilarityLevel
from skillproof.domain.submissions.entities import (
    AttemptStatus,
    PipelineRunStatus,
    SandboxStatus,
    StageCode,
    StageStatus,
    StudentWorkStatus,
)

# --- teacher -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StudentRef:
    id: uuid.UUID
    full_name: str


@dataclass(frozen=True, slots=True)
class SubmissionRow:
    student: StudentRef
    submission_id: uuid.UUID | None
    submitted_at: datetime | None
    attempt_status: AttemptStatus | None
    review_status: RunStatus | None
    similarity_percent: int | None
    similarity_level: SimilarityLevel | None
    ai_generation_percent: int | None
    ai_generation_status: str
    requirements_passed: int | None
    requirements_total: int | None
    grade: int | None


@dataclass(frozen=True, slots=True)
class SubmissionRowsPage:
    items: list[SubmissionRow]
    total: int


@dataclass(frozen=True, slots=True)
class AttemptDTO:
    id: uuid.UUID
    number: int
    kind: SubmissionFormat
    status: AttemptStatus
    submitted_at: datetime
    repo_url: str | None
    commit_sha: str | None
    comment: str | None
    file: FileInfo | None
    archive: FileInfo | None


@dataclass(frozen=True, slots=True)
class SubmissionMetrics:
    similarity_percent: int | None
    similarity_level: SimilarityLevel | None
    ai_generation_percent: int | None
    ai_generation_status: str
    requirements_passed: int | None
    requirements_total: int | None


@dataclass(frozen=True, slots=True)
class ReviewSummary:
    id: uuid.UUID
    number: int
    status: RunStatus
    requirements_passed: int | None
    requirements_total: int | None
    teacher_summary: str | None
    partial_reason: str | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True, slots=True)
class RequirementCheck:
    requirement_id: uuid.UUID
    position: int
    text: str
    status: RequirementResultStatus | None
    explanation: str | None
    evidence: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class GradeDTO:
    value: int
    comment: str | None
    graded_at: datetime


@dataclass(frozen=True, slots=True)
class AssignmentBrief:
    id: uuid.UUID
    title: str
    submission_format: SubmissionFormat
    discipline: NamedRef
    group: NamedRef


@dataclass(frozen=True, slots=True)
class TeacherSubmissionDetail:
    id: uuid.UUID
    assignment: AssignmentBrief
    student: StudentRef
    attempt: AttemptDTO
    attempts_count: int
    metrics: SubmissionMetrics
    review: ReviewSummary | None
    requirements: list[RequirementCheck]
    sandbox_status: SandboxStatus | None
    chat_id: uuid.UUID | None
    grade: GradeDTO | None
    ai_detection: AiDetectionDTO
    scenarios: list[ScenarioCheck] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class ScenarioCheck:
    """Result of an approved check scenario in the latest review (teacher only)."""

    scenario_id: uuid.UUID | None
    title: str
    status: RequirementResultStatus
    explanation: str | None
    evidence: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class AttemptHistoryItem:
    id: uuid.UUID
    number: int
    kind: SubmissionFormat
    status: AttemptStatus
    submitted_at: datetime
    repo_url: str | None
    commit_sha: str | None
    file: FileInfo | None
    review: ReviewSummary | None
    grade: GradeDTO | None


@dataclass(frozen=True, slots=True)
class TeacherQuestion:
    id: uuid.UUID
    kind: QuestionKind
    position: int
    text: str
    options: list[str] | None
    correct_option: int | None
    reference_answer: str | None


@dataclass(frozen=True, slots=True)
class IndividualQuestionDTO:
    id: uuid.UUID
    text: str
    basis: str | None
    reference_answer: str | None
    visible_to_student: bool
    edited_at: datetime | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class IndividualQuestionsDTO:
    items: list[IndividualQuestionDTO]
    generating: bool


@dataclass(frozen=True, slots=True)
class FeedbackItemDTO:
    id: uuid.UUID
    requirement_id: uuid.UUID | None
    requirement_text: str | None
    text: str
    visible_to_student: bool
    edited_at: datetime | None


@dataclass(frozen=True, slots=True)
class SubmissionSortSpec:
    sort: str = "student"
    order: str = "asc"


# --- student -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StudentDisciplineCard:
    id: uuid.UUID
    name: str
    teacher: PersonRef
    pending_count: int
    total_count: int
    nearest_deadline_at: datetime | None
    all_submitted: bool


@dataclass(frozen=True, slots=True)
class StudentAssignmentRow:
    id: uuid.UUID
    title: str
    deadline_at: datetime
    deadline_date: date
    submission_format: SubmissionFormat
    status: StudentWorkStatus
    pipeline_status: PipelineRunStatus | None
    grade: int | None


@dataclass(frozen=True, slots=True)
class StudentDisciplineAssignments:
    discipline: NamedRef
    teacher: PersonRef
    group: NamedRef
    items: list[StudentAssignmentRow]


@dataclass(frozen=True, slots=True)
class StudentRequirement:
    id: uuid.UUID
    position: int
    text: str


@dataclass(frozen=True, slots=True)
class StudentQuestion:
    id: uuid.UUID
    position: int
    text: str


@dataclass(frozen=True, slots=True)
class StudentSubmissionBrief:
    status: StudentWorkStatus
    submitted_at: datetime
    attempt_number: int


@dataclass(frozen=True, slots=True)
class StudentAssignmentDTO:
    id: uuid.UUID
    title: str
    discipline: NamedRef
    teacher: PersonRef
    deadline_at: datetime
    deadline_date: date
    seconds_left: int
    submission_format: SubmissionFormat
    methodology: FileInfo | None
    requirements: list[StudentRequirement]
    open_pool_visible: bool
    open_questions: list[StudentQuestion]
    status: StudentWorkStatus
    submission: StudentSubmissionBrief | None
    can_submit: bool


@dataclass(frozen=True, slots=True)
class PipelineStageDTO:
    code: StageCode
    position: int
    status: StageStatus
    duration_ms: int | None
    log_tail: str | None
    error_excerpt: str | None


@dataclass(frozen=True, slots=True)
class PipelineDTO:
    id: uuid.UUID
    number: int
    status: PipelineRunStatus
    started_at: datetime | None
    finished_at: datetime | None
    can_rerun: bool
    stages: list[PipelineStageDTO]


@dataclass(frozen=True, slots=True)
class StudentAttemptDTO:
    id: uuid.UUID
    number: int
    kind: SubmissionFormat
    submitted_at: datetime
    comment: str | None
    repo_url: str | None
    commit_sha: str | None
    file: FileInfo | None
    archive: FileInfo | None


@dataclass(frozen=True, slots=True)
class StudentIndividualQuestion:
    id: uuid.UUID
    text: str


@dataclass(frozen=True, slots=True)
class StudentFeedback:
    id: uuid.UUID
    requirement_text: str | None
    text: str


@dataclass(frozen=True, slots=True)
class StudentAttemptBrief:
    number: int
    submitted_at: datetime
    status: StudentWorkStatus
    grade: int | None


@dataclass(frozen=True, slots=True)
class StudentSubmissionDTO:
    id: uuid.UUID
    assignment_id: uuid.UUID
    status: StudentWorkStatus
    attempt: StudentAttemptDTO
    pipeline: PipelineDTO | None
    general_questions: list[StudentQuestion]
    individual_questions: list[StudentIndividualQuestion]
    feedback: list[StudentFeedback]
    grade: GradeDTO | None
    attempts: list[StudentAttemptBrief]
    can_resubmit: bool
    autocheck_notice: str | None = None


@dataclass(frozen=True, slots=True)
class SubmitInput:
    repo_url: str | None
    file_id: uuid.UUID | None
    comment: str | None
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class SubmitResult:
    submission_id: uuid.UUID
    attempt_id: uuid.UUID
    replayed: bool = False


@dataclass(frozen=True, slots=True)
class SimilaritySide:
    submission_id: uuid.UUID
    attempt_id: uuid.UUID
    student: StudentRef


@dataclass(frozen=True, slots=True)
class SimilarityPairDTO:
    """Two current submissions with common code outside the template. A signal for the defence, not a verdict."""

    a: SimilaritySide
    b: SimilaritySide
    percent: int
    level: SimilarityLevel
    # [{"a": {"path", "start", "end"}, "b": {...}, "tokens": n}] — line ranges in the checked versions
    fragments: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class SimilarityReportDTO:
    template_excluded: bool
    compared: int
    pairs: list[SimilarityPairDTO]
