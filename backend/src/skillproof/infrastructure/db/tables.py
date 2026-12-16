"""SQLAlchemy Core tables. Domain dataclasses are mapped onto them imperatively in ``mapping.py``."""

from datetime import UTC, datetime
from enum import StrEnum

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql.schema import SchemaItem

from skillproof.domain.assignments.entities import (
    FeedbackMode,
    QuestionKind,
    ScenarioStatus,
    SubmissionFormat,
    UpdatedBy,
    VersionStatus,
)
from skillproof.domain.common.files import FileKind
from skillproof.domain.detection.entities import AiDetectionKind, AiDetectionStatus
from skillproof.domain.identity.entities import Role
from skillproof.domain.reviews.entities import AgentRequestKind, ChatKind, RequirementResultStatus, RunStatus
from skillproof.domain.submissions.entities import (
    AttemptStatus,
    PipelineRunStatus,
    SandboxProviderKind,
    SandboxStatus,
    StageCode,
    StageStatus,
)

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}
metadata = sa.MetaData(naming_convention=NAMING)


def utcnow() -> datetime:
    return datetime.now(UTC)


def enum(cls: type[StrEnum]) -> sa.Enum:
    return sa.Enum(
        cls,
        native_enum=False,
        create_constraint=False,
        length=32,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )


def ts(name: str, nullable: bool = True) -> sa.Column[datetime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def fk(
    name: str,
    target: str,
    *,
    nullable: bool = False,
    ondelete: str | None = None,
    use_alter: bool = False,
    unique: bool = False,
) -> sa.Column[object]:
    return sa.Column(
        name,
        sa.Uuid,
        sa.ForeignKey(target, ondelete=ondelete, use_alter=use_alter),
        nullable=nullable,
        index=not unique,
        unique=unique or None,
    )


def table(name: str, *columns: SchemaItem) -> sa.Table:
    return sa.Table(
        name,
        metadata,
        sa.Column("id", sa.Uuid, primary_key=True),
        *columns,
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, default=utcnow, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            default=utcnow,
            onupdate=utcnow,
            server_default=sa.func.now(),
        ),
    )


def jsonb(name: str, *, nullable: bool = False, default: object = None) -> sa.Column[object]:
    return sa.Column(name, JSONB(none_as_null=True), nullable=nullable, server_default=default)  # type: ignore[arg-type]


# --- 4.1 -----------------------------------------------------------------------------------------

institutes = table(
    "institutes",
    sa.Column("code", sa.String(32), nullable=False, unique=True),
    sa.Column("name", sa.String(300), nullable=False),
)
courses = table(
    "courses",
    fk("institute_id", "institutes.id", ondelete="CASCADE"),
    sa.Column("number", sa.SmallInteger, nullable=False),
    sa.UniqueConstraint("institute_id", "number", name="uq_courses_institute_number"),
)
groups = table(
    "groups",
    fk("course_id", "courses.id", ondelete="CASCADE"),
    sa.Column("name", sa.String(64), nullable=False, unique=True),
)
disciplines = table("disciplines", sa.Column("name", sa.String(300), nullable=False, unique=True))
semesters = table(
    "semesters",
    sa.Column("name", sa.String(200), nullable=False, unique=True),
    sa.Column("starts_on", sa.Date, nullable=False),
    sa.Column("ends_on", sa.Date, nullable=False),
    sa.Column("is_current", sa.Boolean, nullable=False, server_default=sa.false()),
)
users = table(
    "users",
    sa.Column("login", sa.String(100), nullable=False, unique=True),
    sa.Column("password_hash", sa.String(300), nullable=False),
    sa.Column("full_name", sa.String(300), nullable=False),
    sa.Column("short_name", sa.String(200), nullable=False),
    sa.Column("role", enum(Role), nullable=False),
    fk("group_id", "groups.id", nullable=True, ondelete="SET NULL"),
    sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
)
refresh_tokens = table(
    "refresh_tokens",
    fk("user_id", "users.id", ondelete="CASCADE"),
    sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
    sa.Column("family_id", sa.Uuid, nullable=False, index=True),
    ts("expires_at", nullable=False),
    ts("revoked_at"),
    sa.Column("replaced_by", sa.Uuid, nullable=True),
)
teaching_loads = table(
    "teaching_loads",
    fk("teacher_id", "users.id", ondelete="CASCADE"),
    fk("discipline_id", "disciplines.id", ondelete="CASCADE"),
    fk("group_id", "groups.id", ondelete="CASCADE"),
    fk("semester_id", "semesters.id", ondelete="CASCADE"),
    sa.UniqueConstraint("teacher_id", "discipline_id", "group_id", "semester_id", name="uq_teaching_loads_unique"),
)

# --- 4.3 -----------------------------------------------------------------------------------------

files = table(
    "files",
    sa.Column("bucket", sa.String(63), nullable=False),
    sa.Column("object_key", sa.String(500), nullable=False),
    sa.Column("original_name", sa.String(300), nullable=False),
    sa.Column("content_type", sa.String(200), nullable=False),
    sa.Column("size_bytes", sa.BigInteger, nullable=False),
    sa.Column("sha256", sa.String(64), nullable=False, index=True),
    sa.Column("page_count", sa.Integer, nullable=True),
    sa.Column("kind", enum(FileKind), nullable=False),
    fk("uploaded_by", "users.id", nullable=True, ondelete="SET NULL"),
)

# --- 4.2 -----------------------------------------------------------------------------------------

assignments = table(
    "assignments",
    fk("teacher_id", "users.id", ondelete="CASCADE"),
    fk("discipline_id", "disciplines.id"),
    fk("group_id", "groups.id"),
    fk("semester_id", "semesters.id"),
    fk("published_version_id", "assignment_versions.id", nullable=True, ondelete="SET NULL", use_alter=True),
    fk("draft_version_id", "assignment_versions.id", nullable=True, ondelete="SET NULL", use_alter=True),
    ts("deleted_at"),
)
assignment_versions = table(
    "assignment_versions",
    fk("assignment_id", "assignments.id", ondelete="CASCADE"),
    sa.Column("number", sa.Integer, nullable=False),
    sa.Column("status", enum(VersionStatus), nullable=False),
    sa.Column("title", sa.String(300), nullable=False),
    ts("deadline_at", nullable=False),
    sa.Column("submission_format", enum(SubmissionFormat), nullable=False),
    fk("methodology_file_id", "files.id", nullable=True, ondelete="SET NULL"),
    fk("template_file_id", "files.id", nullable=True, ondelete="SET NULL"),
    sa.Column("open_pool_visible", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.Column("feedback_mode", enum(FeedbackMode), nullable=False, server_default=FeedbackMode.MANUAL.value),
    ts("published_at"),
    sa.UniqueConstraint("assignment_id", "number", name="uq_assignment_versions_number"),
)
requirements = table(
    "requirements",
    fk("version_id", "assignment_versions.id", ondelete="CASCADE"),
    sa.Column("position", sa.Integer, nullable=False),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("check_hint", sa.Text, nullable=True),
    jsonb("sources", default=sa.text("'[]'::jsonb")),
    sa.Column("updated_by", enum(UpdatedBy), nullable=False),
)
questions = table(
    "questions",
    fk("version_id", "assignment_versions.id", ondelete="CASCADE"),
    sa.Column("kind", enum(QuestionKind), nullable=False),
    sa.Column("position", sa.Integer, nullable=False),
    sa.Column("text", sa.Text, nullable=False),
    jsonb("options", nullable=True),
    sa.Column("correct_option", sa.Integer, nullable=True),
    sa.Column("reference_answer", sa.Text, nullable=True),
)

# --- 4.4 -----------------------------------------------------------------------------------------

submissions = table(
    "submissions",
    fk("assignment_id", "assignments.id", ondelete="CASCADE"),
    fk("student_id", "users.id", ondelete="CASCADE"),
    fk("current_attempt_id", "submission_attempts.id", nullable=True, ondelete="SET NULL", use_alter=True),
    sa.UniqueConstraint("assignment_id", "student_id", name="uq_submissions_assignment_student"),
)
submission_attempts = table(
    "submission_attempts",
    fk("submission_id", "submissions.id", ondelete="CASCADE"),
    sa.Column("number", sa.Integer, nullable=False),
    fk("assignment_version_id", "assignment_versions.id"),
    sa.Column("kind", enum(SubmissionFormat), nullable=False),
    sa.Column("repo_url", sa.String(500), nullable=True),
    sa.Column("commit_sha", sa.String(64), nullable=True),
    fk("archive_file_id", "files.id", nullable=True, ondelete="SET NULL"),
    fk("file_id", "files.id", nullable=True, ondelete="SET NULL"),
    sa.Column("comment", sa.Text, nullable=True),
    ts("submitted_at", nullable=False),
    sa.Column("status", enum(AttemptStatus), nullable=False),
    sa.Column("idempotency_key", sa.String(100), nullable=True),
    sa.UniqueConstraint("submission_id", "number", name="uq_submission_attempts_number"),
    sa.UniqueConstraint("submission_id", "idempotency_key", name="uq_submission_attempts_idempotency_key"),
)
pipeline_runs = table(
    "pipeline_runs",
    fk("attempt_id", "submission_attempts.id", ondelete="CASCADE"),
    sa.Column("number", sa.Integer, nullable=False),
    sa.Column("status", enum(PipelineRunStatus), nullable=False),
    ts("started_at"),
    ts("finished_at"),
)
pipeline_stages = table(
    "pipeline_stages",
    fk("run_id", "pipeline_runs.id", ondelete="CASCADE"),
    sa.Column("code", enum(StageCode), nullable=False),
    sa.Column("position", sa.SmallInteger, nullable=False),
    sa.Column("status", enum(StageStatus), nullable=False),
    sa.Column("duration_ms", sa.Integer, nullable=True),
    sa.Column("log_tail", sa.Text, nullable=True),
    fk("log_file_id", "files.id", nullable=True, ondelete="SET NULL"),
    sa.Column("error_excerpt", sa.Text, nullable=True),
)
sandboxes = table(
    "sandboxes",
    fk("attempt_id", "submission_attempts.id", ondelete="CASCADE"),
    sa.Column("provider", enum(SandboxProviderKind), nullable=False),
    sa.Column("external_ref", sa.String(200), nullable=True),
    sa.Column("status", enum(SandboxStatus), nullable=False),
    sa.Column("workdir", sa.String(500), nullable=True),
    ts("expires_at"),
)

check_scenarios = table(
    "check_scenarios",
    fk("version_id", "assignment_versions.id", ondelete="CASCADE"),
    sa.Column("title", sa.String(500), nullable=False),
    sa.Column("conditions", sa.Text, nullable=False),
    jsonb("steps", default=sa.text("'[]'::jsonb")),
    sa.Column("expected", sa.Text, nullable=False),
    jsonb("evidence_ids", default=sa.text("'[]'::jsonb")),
    sa.Column("status", enum(ScenarioStatus), nullable=False),
    sa.Column("source_chat_id", sa.Uuid, nullable=True),
)
agent_chats = table(
    "agent_chats",
    sa.Column("kind", enum(ChatKind), nullable=False),
    fk("assignment_version_id", "assignment_versions.id", nullable=True, ondelete="CASCADE"),
    fk("attempt_id", "submission_attempts.id", nullable=True, ondelete="CASCADE"),
    sa.Column("agent_session_id", sa.String(200), nullable=True),
)

# --- 4.5 -----------------------------------------------------------------------------------------

review_runs = table(
    "review_runs",
    fk("attempt_id", "submission_attempts.id", ondelete="CASCADE"),
    sa.Column("number", sa.Integer, nullable=False),
    sa.Column("agent_run_id", sa.String(200), nullable=True, index=True),
    sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
    sa.Column("status", enum(RunStatus), nullable=False),
    sa.Column("requirements_passed", sa.Integer, nullable=True),
    sa.Column("requirements_total", sa.Integer, nullable=True),
    jsonb("report", nullable=True),
    sa.Column("teacher_summary", sa.Text, nullable=True),
    sa.Column("partial_reason", sa.Text, nullable=True),
    sa.Column("error", sa.Text, nullable=True),
    ts("finished_at"),
)
requirement_results = table(
    "requirement_results",
    fk("review_run_id", "review_runs.id", ondelete="CASCADE"),
    fk("requirement_id", "requirements.id", ondelete="CASCADE"),
    sa.Column("status", enum(RequirementResultStatus), nullable=False),
    sa.Column("explanation", sa.Text, nullable=True),
    jsonb("evidence", default=sa.text("'[]'::jsonb")),
)
agent_requests = table(
    "agent_requests",
    sa.Column("kind", enum(AgentRequestKind), nullable=False),
    fk("chat_id", "agent_chats.id", nullable=True, ondelete="SET NULL"),
    fk("attempt_id", "submission_attempts.id", nullable=True, ondelete="CASCADE"),
    fk("review_run_id", "review_runs.id", nullable=True, ondelete="SET NULL"),
    sa.Column("client_message_id", sa.Uuid, nullable=True),
    sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
    sa.Column("agent_run_id", sa.String(200), nullable=True),
    sa.Column("status", enum(RunStatus), nullable=False),
    jsonb("payload", default=sa.text("'{}'::jsonb")),
    sa.Column("error", sa.Text, nullable=True),
    fk("requested_by", "users.id", nullable=True, ondelete="SET NULL"),
)
individual_questions = table(
    "individual_questions",
    fk("attempt_id", "submission_attempts.id", ondelete="CASCADE"),
    fk("review_run_id", "review_runs.id", nullable=True, ondelete="SET NULL"),
    fk("agent_request_id", "agent_requests.id", nullable=True, ondelete="SET NULL"),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("basis", sa.Text, nullable=True),
    sa.Column("reference_answer", sa.Text, nullable=True),
    sa.Column("visible_to_student", sa.Boolean, nullable=False, server_default=sa.false()),
    ts("edited_at"),
)
student_feedback_items = table(
    "student_feedback_items",
    fk("attempt_id", "submission_attempts.id", ondelete="CASCADE"),
    fk("review_run_id", "review_runs.id", nullable=True, ondelete="SET NULL"),
    fk("requirement_id", "requirements.id", nullable=True, ondelete="SET NULL"),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("visible_to_student", sa.Boolean, nullable=False, server_default=sa.false()),
    ts("edited_at"),
)
grades = table(
    "grades",
    fk("attempt_id", "submission_attempts.id", ondelete="CASCADE"),
    sa.Column("value", sa.SmallInteger, nullable=False),
    sa.Column("comment", sa.Text, nullable=True),
    fk("graded_by", "users.id"),
    ts("graded_at", nullable=False),
    sa.UniqueConstraint("attempt_id", name="uq_grades_attempt"),
    sa.CheckConstraint("value BETWEEN 1 AND 5", name="value_range"),
)
similarity_results = table(
    "similarity_results",
    fk("attempt_id", "submission_attempts.id", ondelete="CASCADE"),
    sa.Column("score", sa.Float, nullable=False),
    jsonb("matches", default=sa.text("'[]'::jsonb")),
    sa.Column("excluded_template", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.UniqueConstraint("attempt_id", name="uq_similarity_results_attempt"),
)
ai_detections = table(
    "ai_detections",
    fk("attempt_id", "submission_attempts.id", ondelete="CASCADE", unique=True),
    fk("assignment_version_id", "assignment_versions.id", ondelete="CASCADE"),
    sa.Column("kind", enum(AiDetectionKind), nullable=True),
    sa.Column("status", enum(AiDetectionStatus), nullable=False),
    sa.Column("probability", sa.Float(precision=53), nullable=True),
    sa.Column("percent", sa.SmallInteger, nullable=True),
    sa.Column("model_id", sa.String(200), nullable=True),
    sa.Column("model_revision", sa.String(100), nullable=True),
    sa.Column("algorithm_version", sa.String(200), nullable=True),
    sa.Column("input_fingerprint", sa.String(64), nullable=True, index=True),
    sa.Column("input_object_key", sa.String(500), nullable=True),
    sa.Column("source_sha256", sa.String(64), nullable=True),
    sa.Column("commit_sha", sa.String(64), nullable=True),
    jsonb("coverage", default=sa.text("'{}'::jsonb")),
    sa.Column("reason", sa.Text, nullable=True),
    sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
    sa.Column("generation", sa.Integer, nullable=False, server_default="0"),
    ts("next_attempt_at"),
    ts("started_at"),
    ts("checked_at"),
    sa.CheckConstraint("percent BETWEEN 0 AND 100", name="percent_range"),
    sa.CheckConstraint("probability >= 0 AND probability <= 1", name="probability_range"),
)

sa.Index(
    "ix_assignment_versions_title_trgm",
    assignment_versions.c.title,
    postgresql_using="gin",
    postgresql_ops={"title": "gin_trgm_ops"},
)
sa.Index("ix_groups_name_trgm", groups.c.name, postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"})
sa.Index(
    "ix_disciplines_name_trgm", disciplines.c.name, postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"}
)
