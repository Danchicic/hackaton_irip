"""Student DTOs. They never contain reference answers, reports, summaries, hidden questions or
hidden feedback — those fields simply do not exist here."""

import uuid
from datetime import date, datetime

from pydantic import Field

from skillproof.domain.assignments.entities import SubmissionFormat
from skillproof.domain.submissions.entities import PipelineRunStatus, StageCode, StageStatus, StudentWorkStatus
from skillproof.presentation.api.schemas.base import RequestSchema, Schema
from skillproof.presentation.api.schemas.common import FileInfo, NamedRef, PersonRef


class StudentDiscipline(Schema):
    id: uuid.UUID
    name: str
    teacher: PersonRef
    pending_count: int = Field(description="Работ ждут сдачи")
    total_count: int
    nearest_deadline_at: datetime | None = Field(description="Ближайший дедлайн несданной работы")
    all_submitted: bool


class StudentDisciplineList(Schema):
    items: list[StudentDiscipline]


class StudentAssignmentRow(Schema):
    id: uuid.UUID
    title: str
    deadline_at: datetime
    deadline_date: date
    submission_format: SubmissionFormat
    status: StudentWorkStatus
    pipeline_status: PipelineRunStatus | None = Field(description="Только для GitHub; `null` → «—»")
    grade: int | None


class StudentDisciplineAssignments(Schema):
    discipline: NamedRef
    teacher: PersonRef
    group: NamedRef
    items: list[StudentAssignmentRow]


class StudentRequirement(Schema):
    id: uuid.UUID
    position: int
    text: str


class StudentQuestion(Schema):
    id: uuid.UUID
    position: int
    text: str


class StudentSubmissionBrief(Schema):
    status: StudentWorkStatus
    submitted_at: datetime
    attempt_number: int


class StudentAssignment(Schema):
    id: uuid.UUID
    title: str
    discipline: NamedRef
    teacher: PersonRef
    deadline_at: datetime
    deadline_date: date
    seconds_left: int = Field(description="Остаток времени до дедлайна, не меньше 0")
    submission_format: SubmissionFormat
    methodology: FileInfo | None
    requirements: list[StudentRequirement]
    open_pool_visible: bool
    open_questions: list[StudentQuestion] = Field(description="Открытый пул; пустой, если пул скрыт")
    status: StudentWorkStatus
    submission: StudentSubmissionBrief | None
    can_submit: bool


class SubmissionCreate(RequestSchema):
    repo_url: str | None = Field(default=None, max_length=500, description="Для формата GitHub")
    file_id: uuid.UUID | None = Field(default=None, description="Для формата «файл»: id из `POST /api/files`")
    comment: str | None = Field(default=None, max_length=4000)


class PipelineStage(Schema):
    code: StageCode
    position: int
    status: StageStatus
    duration_ms: int | None
    log_tail: str | None = Field(description="Последние строки лога этапа")
    error_excerpt: str | None


class Pipeline(Schema):
    id: uuid.UUID
    number: int
    status: PipelineRunStatus
    started_at: datetime | None
    finished_at: datetime | None
    can_rerun: bool
    stages: list[PipelineStage]


class StudentAttempt(Schema):
    id: uuid.UUID
    number: int
    kind: SubmissionFormat
    submitted_at: datetime
    comment: str | None
    repo_url: str | None
    commit_sha: str | None
    file: FileInfo | None
    archive: FileInfo | None = Field(
        description="Проверяемый снимок исходников (архив коммита GitHub или нормализованный ZIP); "
        "`null`, пока этап получения исходников не прошёл"
    )


class StudentIndividualQuestion(Schema):
    id: uuid.UUID
    text: str


class StudentFeedback(Schema):
    id: uuid.UUID
    requirement_text: str | None
    text: str


class StudentGrade(Schema):
    value: int
    comment: str | None
    graded_at: datetime


class StudentAttemptBrief(Schema):
    number: int
    submitted_at: datetime
    status: StudentWorkStatus
    grade: int | None


class StudentSubmission(Schema):
    id: uuid.UUID
    assignment_id: uuid.UUID
    status: StudentWorkStatus
    attempt: StudentAttempt
    pipeline: Pipeline | None = Field(description="Только для GitHub")
    general_questions: list[StudentQuestion] = Field(description="Открытый пул, если он показан студентам")
    individual_questions: list[StudentIndividualQuestion] = Field(description="Только открытые преподавателем")
    feedback: list[StudentFeedback] = Field(description="Только открытые преподавателем замечания")
    grade: StudentGrade | None
    attempts: list[StudentAttemptBrief]
    can_resubmit: bool
    autocheck_notice: str | None = Field(
        default=None,
        description="Технический сбой автопроверки и следующий шаг; это не замечание к работе (история 2)",
    )
