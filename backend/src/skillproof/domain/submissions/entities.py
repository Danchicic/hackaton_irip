import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from skillproof.domain.assignments.entities import SubmissionFormat
from skillproof.domain.common.ids import new_id


class AttemptStatus(StrEnum):
    DEPLOYING = "deploying"
    DEPLOY_FAILED = "deploy_failed"
    REVIEWING = "reviewing"
    REVIEWED = "reviewed"


class StudentWorkStatus(StrEnum):
    """What the student sees (section 4.4)."""

    NOT_SUBMITTED = "not_submitted"
    DEPLOYING = "deploying"
    DEPLOY_FAILED = "deploy_failed"
    REVIEWING = "reviewing"
    CHECKED = "checked"  # the automatic check finished; waiting for the defense and the grade
    GRADED = "graded"


class PipelineRunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class StageCode(StrEnum):
    CLONE = "clone"
    BUILD = "build"
    UP = "up"


STAGE_ORDER: tuple[StageCode, ...] = (StageCode.CLONE, StageCode.BUILD, StageCode.UP)


class StageStatus(StrEnum):
    WAITING = "waiting"
    RUNNING = "running"
    OK = "ok"
    FAILED = "failed"
    SKIPPED = "skipped"


class SandboxProviderKind(StrEnum):
    LOCAL_DOCKER = "local_docker"
    VM = "vm"


class SandboxStatus(StrEnum):
    PROVISIONING = "provisioning"
    READY = "ready"
    DEPLOYED = "deployed"
    STOPPED = "stopped"
    FAILED = "failed"


@dataclass(eq=False, kw_only=True)
class Submission:
    assignment_id: uuid.UUID
    student_id: uuid.UUID
    current_attempt_id: uuid.UUID | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class SubmissionAttempt:
    submission_id: uuid.UUID
    number: int
    assignment_version_id: uuid.UUID
    kind: SubmissionFormat
    submitted_at: datetime
    status: AttemptStatus
    repo_url: str | None = None
    commit_sha: str | None = None
    archive_file_id: uuid.UUID | None = None
    file_id: uuid.UUID | None = None
    comment: str | None = None
    # `Idempotency-Key` of the request that created the attempt: a retry of that request returns this attempt
    idempotency_key: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class PipelineRun:
    attempt_id: uuid.UUID
    number: int
    status: PipelineRunStatus = PipelineRunStatus.QUEUED
    started_at: datetime | None = None
    finished_at: datetime | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class PipelineStage:
    run_id: uuid.UUID
    code: StageCode
    position: int
    status: StageStatus = StageStatus.WAITING
    duration_ms: int | None = None
    log_tail: str | None = None
    log_file_id: uuid.UUID | None = None
    error_excerpt: str | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(eq=False, kw_only=True)
class Sandbox:
    attempt_id: uuid.UUID
    provider: SandboxProviderKind
    status: SandboxStatus = SandboxStatus.PROVISIONING
    external_ref: str | None = None
    workdir: str | None = None
    expires_at: datetime | None = None
    id: uuid.UUID = field(default_factory=new_id)
    created_at: datetime | None = None
    updated_at: datetime | None = None
