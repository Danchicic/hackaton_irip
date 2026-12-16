import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import Field

from skillproof.domain.assignments.entities import (
    AssignmentStatus,
    FeedbackMode,
    LockableField,
    QuestionKind,
    ScenarioStatus,
    SubmissionFormat,
    UpdatedBy,
)
from skillproof.domain.reviews.entities import RequirementResultStatus, RunStatus, SimilarityLevel
from skillproof.domain.submissions.entities import AttemptStatus, SandboxStatus
from skillproof.presentation.api.schemas.base import RequestSchema, Schema
from skillproof.presentation.api.schemas.common import FileInfo, GroupWithCount, NamedRef, SemesterInfo

# --- 5.2 главная ---------------------------------------------------------------------------------

AssignmentSortField = Literal["title", "group", "discipline", "created_at", "deadline", "submitted", "status"]
SortOrder = Literal["asc", "desc"]


class TeacherAssignmentRow(Schema):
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


class TeacherAssignmentList(Schema):
    items: list[TeacherAssignmentRow]
    total: int
    semester: SemesterInfo | None


class StatusOption(Schema):
    value: AssignmentStatus
    label: str


class CourseNode(Schema):
    id: uuid.UUID
    number: int
    groups: list[NamedRef]


class InstituteNode(Schema):
    id: uuid.UUID
    code: str
    name: str
    courses: list[CourseNode]


class TeacherFilters(Schema):
    statuses: list[StatusOption]
    disciplines: list[NamedRef]
    institutes: list[InstituteNode]


# --- 5.3 мастер ----------------------------------------------------------------------------------


class DisciplineWithGroups(Schema):
    id: uuid.UUID
    name: str
    groups: list[GroupWithCount]


class TeachingLoad(Schema):
    semester: SemesterInfo | None
    disciplines: list[DisciplineWithGroups]


class RequirementSource(Schema):
    kind: Literal["methodology", "memory", "chat", "manual", "profile"]
    label: str | None = Field(default=None, description="Например «Раздел 2 методички»")
    ref: str | None = None


class Requirement(Schema):
    id: uuid.UUID
    position: int
    text: str
    check_hint: str | None
    sources: list[RequirementSource]
    updated_by: UpdatedBy
    updated_at: datetime


class RequirementList(Schema):
    items: list[Requirement]


class Question(Schema):
    id: uuid.UUID
    kind: QuestionKind
    position: int
    text: str
    options: list[str] | None = Field(description="Варианты закрытого вопроса")
    correct_option: int | None = Field(description="Индекс верного варианта в `options`")
    reference_answer: str | None


class Scenario(Schema):
    id: uuid.UUID
    title: str
    conditions: str
    steps: list[str]
    expected: str
    evidence_ids: list[str]
    status: ScenarioStatus
    created_at: datetime


class ScenarioList(Schema):
    items: list[Scenario]


class AssignmentDraft(Schema):
    assignment_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    is_published: bool = Field(description="У задания уже есть опубликованная версия (экран 6а)")
    title: str
    discipline: NamedRef
    group: GroupWithCount
    deadline_at: datetime
    deadline_date: date
    submission_format: SubmissionFormat
    methodology: FileInfo | None
    template: FileInfo | None = Field(description="Стартовый код (ZIP), исключается при сравнении сдач")
    open_pool_visible: bool
    feedback_mode: FeedbackMode = Field(
        description="`auto` — студент сразу видит ограниченные замечания автопроверки; "
        "`manual` — замечания и вопросы видны после публикации преподавателем"
    )
    requirements: list[Requirement]
    questions: list[Question]
    scenarios: list[Scenario]
    chat_id: uuid.UUID | None = Field(description="Чат AssignmentAgent; `null`, пока чат не открыт")
    locked_fields: list[LockableField]
    updated_at: datetime


class AssignmentCreate(RequestSchema):
    title: str = Field(min_length=1, max_length=300)
    discipline_id: uuid.UUID
    group_id: uuid.UUID
    deadline_date: date = Field(description="Дата дедлайна; срок — 23:59:59 этой даты в `APP_TIMEZONE`")
    submission_format: SubmissionFormat
    methodology_file_id: uuid.UUID | None = None
    template_file_id: uuid.UUID | None = Field(default=None, description="ZIP стартового кода (`kind=template`)")
    feedback_mode: FeedbackMode = FeedbackMode.MANUAL


class DraftPatch(RequestSchema):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    discipline_id: uuid.UUID | None = None
    group_id: uuid.UUID | None = None
    deadline_date: date | None = None
    submission_format: SubmissionFormat | None = None
    methodology_file_id: uuid.UUID | None = Field(default=None, description="`null` — убрать методичку")
    template_file_id: uuid.UUID | None = Field(default=None, description="`null` — убрать стартовый код")
    open_pool_visible: bool | None = None
    feedback_mode: FeedbackMode | None = None


class RequirementInput(RequestSchema):
    id: uuid.UUID | None = Field(default=None, description="Существующее требование; без `id` — новое")
    text: str = Field(min_length=1, max_length=2000)
    check_hint: str | None = Field(default=None, max_length=2000)


class QuestionInput(RequestSchema):
    id: uuid.UUID | None = None
    kind: QuestionKind
    text: str = Field(min_length=1, max_length=2000)
    options: list[str] | None = None
    correct_option: int | None = Field(default=None, ge=0)
    reference_answer: str | None = Field(default=None, max_length=5000)


class DraftReplace(RequestSchema):
    title: str = Field(min_length=1, max_length=300)
    discipline_id: uuid.UUID
    group_id: uuid.UUID
    deadline_date: date
    submission_format: SubmissionFormat
    methodology_file_id: uuid.UUID | None = None
    template_file_id: uuid.UUID | None = None
    open_pool_visible: bool
    feedback_mode: FeedbackMode = FeedbackMode.MANUAL
    requirements: list[RequirementInput]
    questions: list[QuestionInput]
    publish: bool = Field(default=False, description="Опубликовать версию в той же транзакции")


class PublishResult(Schema):
    assignment_id: uuid.UUID
    version_id: uuid.UUID
    version_number: int
    published_at: datetime


class DraftSaveResult(Schema):
    assignment_id: uuid.UUID
    published: PublishResult | None = Field(description="Заполнено, если запрос был с `publish: true`")
    draft: AssignmentDraft | None = Field(description="Черновик после сохранения; `null` после публикации")


class RequirementCreate(RequestSchema):
    text: str = Field(min_length=1, max_length=2000)
    check_hint: str | None = Field(default=None, max_length=2000)


class RequirementPatch(RequestSchema):
    text: str | None = Field(default=None, min_length=1, max_length=2000)
    check_hint: str | None = Field(default=None, max_length=2000)


class RequirementOrder(RequestSchema):
    ids: list[uuid.UUID] = Field(description="Все требования черновика в новом порядке")


class QuestionCreate(RequestSchema):
    kind: QuestionKind
    text: str = Field(min_length=1, max_length=2000)
    options: list[str] | None = None
    correct_option: int | None = Field(default=None, ge=0)
    reference_answer: str | None = Field(default=None, max_length=5000)


class QuestionPatch(RequestSchema):
    text: str | None = Field(default=None, min_length=1, max_length=2000)
    options: list[str] | None = None
    correct_option: int | None = Field(default=None, ge=0)
    reference_answer: str | None = Field(default=None, max_length=5000)


class QuestionsGenerate(RequestSchema):
    kind: QuestionKind
    count: int = Field(default=3, ge=1, le=10)
    client_message_id: uuid.UUID


class AssignmentChatMessageCreate(RequestSchema):
    text: str = Field(min_length=1, max_length=8000)
    use_methodology: bool = True
    use_memory: bool = True
    client_message_id: uuid.UUID = Field(description="UUID от фронтенда; повтор с тем же значением не создаёт запуск")


# --- чат (общий формат docs/agents/prd.md, раздел 8) ---------------------------------------------


class ChatStep(Schema):
    node: str | None = None
    tool: str | None = None
    status: str
    summary: str | None = None


class ChatEvidence(Schema):
    id: str
    kind: Literal["file", "page", "log", "test", "http"]
    ref: Any = Field(description="Ссылка на источник: файл и строки, страница, журнал, тест, HTTP")
    excerpt: str | None = None
    run_id: str | None = None


class ChatMessage(Schema):
    id: str
    role: Literal["teacher", "assistant"]
    text: str
    created_at: datetime
    run_id: str | None = None
    run_status: RunStatus | None = None
    steps: list[ChatStep] = Field(default_factory=list)
    evidence: list[ChatEvidence] = Field(default_factory=list)
    draft: dict[str, Any] | None = None


class ChatHistory(Schema):
    chat_id: uuid.UUID
    items: list[ChatMessage]


class ChatAccepted(Schema):
    chat_id: uuid.UUID
    client_message_id: uuid.UUID


# --- 5.4 работа ----------------------------------------------------------------------------------


class AssignmentCounters(Schema):
    submitted: int = Field(description="Сдано (студентов с попыткой)")
    total_students: int
    awaiting_grade: int = Field(description="Ждут оценки")
    graded: int = Field(description="Оценено")


class TeacherAssignmentDetail(Schema):
    id: uuid.UUID
    title: str
    discipline: NamedRef
    group: GroupWithCount
    deadline_at: datetime
    deadline_date: date
    submission_format: SubmissionFormat
    status: AssignmentStatus
    version_number: int
    has_draft: bool = Field(description="Есть незавершённый черновик правки (экран 6а)")
    open_pool_visible: bool
    feedback_mode: FeedbackMode
    methodology: FileInfo | None
    template: FileInfo | None
    version_id: uuid.UUID = Field(description="Опубликованная версия задания")
    requirements: list[Requirement] = Field(description="Требования опубликованной версии с источниками")
    counters: AssignmentCounters


SubmissionSortField = Literal[
    "student", "submitted_at", "similarity", "ai_generation", "requirements", "grade", "status"
]


class StudentRef(Schema):
    id: uuid.UUID
    full_name: str


AiGenerationStatus = Literal[
    "pending",
    "running",
    "done",
    "partial",
    "insufficient_data",
    "unsupported_language",
    "not_applicable",
    "disabled",
    "failed",
    "not_checked",
]
AI_STATUS_DESCRIPTION = (
    "Состояние расчёта вероятности ИИ-генерации текущей попытки: `pending`/`running` — «Проверяем»; "
    "`done` — процент; `partial` — процент по обработанному материалу и «Проверено частично»; "
    "`insufficient_data` — «Недостаточно данных»; `unsupported_language` — «Язык не поддерживается»; "
    "`not_applicable` (ZIP с компьютера), `disabled`, `not_checked` (работа сдана до появления расчёта) — «—»; "
    "`failed` — «Проверка недоступна»"
)
AI_PERCENT_DESCRIPTION = (
    "Целое 0–100 только для `done` и `partial`: вероятность модели × 100, округление половины вверх, "
    "считается один раз на сервере. Иначе `null`. Сигнал только для преподавателя: на оценку не влияет"
)


class AssignmentSubmissionRow(Schema):
    student: StudentRef
    submission_id: uuid.UUID | None = Field(description="`null` — студент не сдал работу")
    submitted_at: datetime | None
    attempt_status: AttemptStatus | None
    review_status: RunStatus | None
    similarity_percent: int | None
    similarity_level: SimilarityLevel | None
    ai_generation_percent: int | None = Field(description=AI_PERCENT_DESCRIPTION)
    ai_generation_status: AiGenerationStatus = Field(description=AI_STATUS_DESCRIPTION)
    requirements_passed: int | None
    requirements_total: int | None
    grade: int | None = Field(description="`null` → «Оценить»")


class AssignmentSubmissionList(Schema):
    items: list[AssignmentSubmissionRow]
    total: int


# --- 5.5 сдача глазами преподавателя -------------------------------------------------------------


class AttemptInfo(Schema):
    id: uuid.UUID
    number: int
    kind: SubmissionFormat
    status: AttemptStatus
    submitted_at: datetime
    repo_url: str | None
    commit_sha: str | None
    comment: str | None
    file: FileInfo | None = Field(description="Загруженный файл работы: документ или исходный ZIP проекта")
    archive: FileInfo | None = Field(
        description="Проверяемый снимок исходников: архив коммита (GitHub) или нормализованный ZIP (`archive`)"
    )


class SubmissionMetrics(Schema):
    similarity_percent: int | None
    similarity_level: SimilarityLevel | None
    ai_generation_percent: int | None = Field(description=AI_PERCENT_DESCRIPTION)
    ai_generation_status: AiGenerationStatus = Field(description=AI_STATUS_DESCRIPTION)
    requirements_passed: int | None
    requirements_total: int | None


class AiDetectionLanguageCount(Schema):
    language: Literal["python", "java", "cpp"]
    files: int


class AiDetectionExclusion(Schema):
    reason: Literal[
        "dependency",
        "build_artifact",
        "vcs",
        "generated",
        "binary",
        "template",
        "ambiguous_language",
        "unsupported_language",
        "read_limit",
        "volume_limit",
        "empty",
        "not_source",
    ] = Field(description="Почему файлы не отправлены модели")
    count: int
    examples: list[str] = Field(description="До 10 путей для примера")


class AiDetectionCodeCoverage(Schema):
    files_checked: int = Field(description="Файлов отправлено модели")
    languages: list[AiDetectionLanguageCount]
    tokens: int | None = Field(description="Содержательных токенов, учтённых моделью")
    windows: int | None
    excluded: list[AiDetectionExclusion]
    unsupported_languages: list[str] = Field(description="«JavaScript (3)» — исходники, которые модель не проверяет")
    template_applied: bool = Field(description="Стартовый код версии задания вычтен")


class AiDetectionTextCoverage(Schema):
    extracted_chars: int = Field(description="Символов текста из разбора документа (без служебной пометки)")
    sent_chars: int = Field(description="Символов отправлено модели после исключений")
    processed_chars: int | None = Field(description="Символов, обработанных моделью")
    processed_share: float | None = Field(description="Доля отправленного текста, обработанная моделью, 0–1")
    source_truncated: bool = Field(description="Разбор документа обрезал текст: исходный объём неизвестен")
    model_truncated: bool
    truncation_reason: Literal["max_chars", "max_windows"] | None
    excluded_methodology_chars: int
    excluded_code_chars: int
    methodology_applied: bool


class AiDetectionCoverage(Schema):
    code: AiDetectionCodeCoverage | None
    text: AiDetectionTextCoverage | None


class AiDetection(Schema):
    status: AiGenerationStatus = Field(description=AI_STATUS_DESCRIPTION)
    kind: Literal["code", "text"] | None = Field(
        description="`code` — исходники GitHub (CodeGenDetect-CodeBert), `text` — отчёт (ModernBERT), "
        "`null` — формат без расчёта"
    )
    percent: int | None = Field(description=AI_PERCENT_DESCRIPTION)
    probability: float | None = Field(description="Исходная вероятность модели 0–1 без округления")
    model_id: str | None
    model_revision: str | None
    algorithm_version: str | None = Field(description="Версия подготовки SkillProof и агрегации детектора")
    input_fingerprint: str | None = Field(description="sha256 подготовленного входа модели")
    commit_sha: str | None = Field(description="Коммит, по снимку которого считали (GitHub)")
    coverage: AiDetectionCoverage | None
    reason: str | None = Field(description="Причина частичного охвата, отсутствия числа или сбоя — безопасный текст")
    attempts: int = Field(description="Сколько раз запускался расчёт")
    checked_at: datetime | None
    can_rerun: bool = Field(description="Доступен повтор расчёта по сохранённому входу")


class AiDetectionRerunAccepted(Schema):
    status: AiGenerationStatus


class AiDetectionInput(Schema):
    fingerprint: str = Field(description="sha256 канонического JSON `payload`")
    algorithm_version: str
    payload: dict[str, Any] = Field(description="Точное тело `POST /v1/detect` детектора")


class ReviewSummary(Schema):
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


class RequirementCheck(Schema):
    requirement_id: uuid.UUID
    position: int
    text: str
    status: RequirementResultStatus | None = Field(description="`null` — проверки ещё нет")
    explanation: str | None
    evidence: list[dict[str, Any]]


class ScenarioCheck(Schema):
    scenario_id: uuid.UUID | None
    title: str
    status: RequirementResultStatus
    explanation: str | None
    evidence: list[dict[str, Any]]


class GradeInfo(Schema):
    value: int
    comment: str | None
    graded_at: datetime


class AssignmentBrief(Schema):
    id: uuid.UUID
    title: str
    submission_format: SubmissionFormat
    discipline: NamedRef
    group: NamedRef


class TeacherSubmission(Schema):
    id: uuid.UUID
    assignment: AssignmentBrief
    student: StudentRef
    attempt: AttemptInfo
    attempts_count: int
    metrics: SubmissionMetrics
    review: ReviewSummary | None
    requirements: list[RequirementCheck]
    sandbox_status: SandboxStatus | None = Field(description="Состояние песочницы для строки чата (GitHub)")
    chat_id: uuid.UUID | None
    grade: GradeInfo | None
    ai_detection: AiDetection = Field(
        description="Вероятность ИИ-генерации: источник, модель, охват, причина (только преподавателю)"
    )
    scenarios: list[ScenarioCheck] = Field(
        description="Утверждённые сценарии проверок, выполненные в последней проверке (только преподавателю)"
    )


class SourceVersion(Schema):
    attempt_id: uuid.UUID
    attempt_number: int
    version: str = Field(description="Коммит проверенной версии или `sha256:<архив>` для ZIP")


class SourceTree(Schema):
    source: SourceVersion
    files: list[str] = Field(description="Пути файлов проверенной версии")


class SourceFile(Schema):
    source: SourceVersion
    path: str
    content: str = Field(description="Текст файла (UTF-8); пусто для бинарного")
    total_lines: int
    truncated: bool = Field(description="Файл обрезан до 512 КБ")
    binary: bool


class AttemptHistoryItem(Schema):
    id: uuid.UUID
    number: int
    kind: SubmissionFormat
    status: AttemptStatus
    submitted_at: datetime
    repo_url: str | None
    commit_sha: str | None
    file: FileInfo | None
    review: ReviewSummary | None
    grade: GradeInfo | None


class AttemptHistory(Schema):
    items: list[AttemptHistoryItem]


class SubmissionQuestionList(Schema):
    items: list[Question]


class IndividualQuestion(Schema):
    id: uuid.UUID
    text: str
    basis: str | None
    reference_answer: str | None
    visible_to_student: bool
    edited_at: datetime | None
    created_at: datetime


class IndividualQuestionList(Schema):
    items: list[IndividualQuestion]
    generating: bool = Field(description="Идёт генерация «Сгенерировать ещё»")


class IndividualQuestionPatch(RequestSchema):
    text: str | None = Field(default=None, min_length=1, max_length=4000)
    visible_to_student: bool | None = None


class VisibilityUpdate(RequestSchema):
    visible: bool


class GenerationAccepted(Schema):
    request_id: uuid.UUID


class FeedbackItem(Schema):
    id: uuid.UUID
    requirement_id: uuid.UUID | None
    requirement_text: str | None
    text: str
    visible_to_student: bool
    edited_at: datetime | None


class FeedbackList(Schema):
    items: list[FeedbackItem]


class FeedbackPatch(RequestSchema):
    text: str | None = Field(default=None, min_length=1, max_length=4000)
    visible_to_student: bool | None = None


class GradeUpdate(RequestSchema):
    value: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=4000)


class ReviewRerunAccepted(Schema):
    review_run_id: uuid.UUID
    status: RunStatus


class SubmissionChatMessageCreate(RequestSchema):
    text: str = Field(min_length=1, max_length=8000)
    client_message_id: uuid.UUID


class MemoryRule(Schema):
    id: str
    discipline_id: uuid.UUID
    text: str
    source_ref: str | None


class MemoryRuleList(Schema):
    items: list[MemoryRule]


class PreferenceBasis(Schema):
    assignment_id: uuid.UUID | None
    assignment_title: str | None
    discipline_name: str | None
    version_number: int


class Preference(Schema):
    """Preference inferred from the teacher's chats; `basis` lists the assignments that confirm it."""

    id: str
    scope: Literal["general", "subject"]
    discipline_id: uuid.UUID | None
    discipline_name: str | None
    kind: Literal["formulation", "verification"]
    statement: str
    applies_when: str
    action: str
    state: Literal["observed", "active", "suspended"]
    state_reason: str | None
    version: int
    edited_by_teacher: bool
    updated_at: datetime
    basis: list[PreferenceBasis]


class PreferenceList(Schema):
    items: list[Preference]


class PreferencePatch(RequestSchema):
    statement: str | None = Field(default=None, min_length=1, max_length=500)
    applies_when: str | None = Field(default=None, max_length=500)
    action: str | None = Field(default=None, min_length=1, max_length=1000)


class MemoryRuleCreate(RequestSchema):
    discipline_id: uuid.UUID
    text: str = Field(min_length=1, max_length=2000)


class MemoryRulePatch(RequestSchema):
    discipline_id: uuid.UUID
    text: str = Field(min_length=1, max_length=2000)


class SimilarityPlace(Schema):
    path: str
    start: int
    end: int


class SimilarityFragment(Schema):
    a: SimilarityPlace
    b: SimilarityPlace
    tokens: int


class SimilaritySide(Schema):
    submission_id: uuid.UUID
    attempt_id: uuid.UUID
    student: StudentRef


class SimilarityPair(Schema):
    a: SimilaritySide
    b: SimilaritySide
    percent: int = Field(description="Доля собственного кода (без шаблона), совпавшего с другой работой")
    level: SimilarityLevel
    fragments: list[SimilarityFragment] = Field(description="Совпавшие фрагменты: файл и строки в обеих версиях")


class SimilarityReport(Schema):
    template_excluded: bool = Field(description="Шаблон преподавателя задан и исключён из сравнения")
    compared: int = Field(description="Сколько текущих сдач уже сравнено")
    pairs: list[SimilarityPair]


class SimilarityRunResult(Schema):
    compared: int
