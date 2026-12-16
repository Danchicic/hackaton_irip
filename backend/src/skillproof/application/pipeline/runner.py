"""Deployment pipeline for code submissions (section 7.2): clone (or unpack a ZIP) → build → up."""

import asyncio
import hashlib
import shlex
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import timedelta

import structlog

from skillproof.application.detection.service import AiDetectionScheduler
from skillproof.application.files.archive import normalize_archive
from skillproof.application.files.service import archive_limits
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.sandbox import Sandbox as SandboxConn
from skillproof.application.interfaces.sandbox import SandboxProvider, SandboxRef, SandboxSpec
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.tasks import START_REVIEW, TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.pipeline.compose import parse_compose_ps
from skillproof.application.submissions.common import notify_submission
from skillproof.config import Settings
from skillproof.domain.assignments.entities import SubmissionFormat
from skillproof.domain.common.errors import ConflictError, ValidationError
from skillproof.domain.common.files import FileKind, StoredFile
from skillproof.domain.common.ids import new_id
from skillproof.domain.submissions.entities import (
    AttemptStatus,
    PipelineRunStatus,
    PipelineStage,
    Sandbox,
    SandboxStatus,
    StageCode,
    StageStatus,
    Submission,
    SubmissionAttempt,
)

logger = structlog.get_logger()

LOG_TAIL_LINES = 200
ERROR_EXCERPT_LINES = 15
LOG_FLUSH_INTERVAL_S = 0.4
GIT_ENV = {"GIT_TERMINAL_PROMPT": "0"}
ARCHIVE_PATH = "/tmp/skillproof-repo.zip"  # noqa: S108 - path inside the sandbox, not on the host
_semaphore: asyncio.Semaphore | None = None


def _limiter(size: int) -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(max(1, size))
    return _semaphore


class StageFailedError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class DeployFailedError(Exception):
    """Launching the selected version failed: a fact about the environment or the build, with its log."""

    def __init__(self, reason: str, log_tail: str, duration_ms: int) -> None:
        super().__init__(reason)
        self.reason = reason
        self.log_tail = log_tail
        self.duration_ms = duration_ms


@dataclass(frozen=True, slots=True)
class DeployReport:
    """Result of ``deploy_in_place``: which version of which attempt is running in which sandbox."""

    sandbox_id: uuid.UUID
    attempt_id: uuid.UUID
    attempt_number: int
    version: str
    services: list[str]
    log_tail: str
    duration_ms: int
    status: str = "deployed"  # deployed | failed
    reason: str | None = None


StatusCallback = Callable[[str], Awaitable[None]]


@dataclass(slots=True)
class StageLog:
    """Collects command output of one stage and streams it to ``pipeline.log``."""

    publish: Callable[[list[str]], Awaitable[None]] | None
    lines: list[str] = field(default_factory=list)
    _pending: list[str] = field(default_factory=list)
    _partial: str = ""
    _last_flush: float = 0.0

    async def write(self, chunk: str) -> None:
        text = self._partial + chunk.replace("\r\n", "\n")
        *complete, self._partial = text.split("\n")
        self.lines.extend(complete)
        self._pending.extend(complete)
        if time.monotonic() - self._last_flush >= LOG_FLUSH_INTERVAL_S:
            await self.flush()

    async def line(self, text: str) -> None:
        await self.write(text + "\n")

    async def flush(self) -> None:
        if self._partial:
            self.lines.append(self._partial)
            self._pending.append(self._partial)
            self._partial = ""
        if self._pending and self.publish is not None:
            await self.publish(self._pending)
        self._pending = []
        self._last_flush = time.monotonic()

    def tail(self, count: int) -> str:
        return "\n".join(self.lines[-count:])


class PipelineService:
    def __init__(
        self,
        uow: UnitOfWork,
        provider: SandboxProvider,
        storage: FileStorage,
        events: EventPublisher,
        tasks: TaskQueue,
        detection: AiDetectionScheduler,
        clock: Clock,
        settings: Settings,
    ) -> None:
        self._uow = uow
        self._detection = detection
        self._provider = provider
        self._storage = storage
        self._events = events
        self._tasks = tasks
        self._clock = clock
        self._settings = settings

    # --- pipeline run ----------------------------------------------------------------------------

    async def run(self, attempt_id: uuid.UUID, run_id: uuid.UUID) -> None:
        async with _limiter(self._settings.pipeline_concurrency):
            await self._run(attempt_id, run_id)

    async def _run(self, attempt_id: uuid.UUID, run_id: uuid.UUID) -> None:
        run = await self._uow.pipeline_runs.get(run_id)
        attempt = await self._uow.attempts.get(attempt_id)
        if run is None or attempt is None or run.status is not PipelineRunStatus.QUEUED:
            return
        submission = await self._uow.submissions.get(attempt.submission_id)
        assert submission is not None
        structlog.contextvars.bind_contextvars(attempt_id=str(attempt.id), pipeline_run_id=str(run.id))
        stages = {s.code: s for s in await self._uow.pipeline_stages.list_by_run(run.id)}
        run.status = PipelineRunStatus.RUNNING
        run.started_at = self._clock.now()
        await self._uow.commit()
        logger.info("pipeline_started", number=run.number)

        sandbox: Sandbox | None = None
        failed = False
        try:
            sandbox, ref = await self._provision(attempt)
            async with await self._provider.connect(ref) as box:
                for code in (StageCode.CLONE, StageCode.BUILD, StageCode.UP):
                    stage = stages[code]
                    if failed:
                        stage.status = StageStatus.SKIPPED
                        continue
                    ok = await self._execute_stage(box, ref, attempt, submission, stage, pin_commit=False)
                    failed = not ok
                    if ok and code is StageCode.CLONE and attempt.kind is SubmissionFormat.GITHUB:
                        await self._detection_snapshot_saved(attempt, submission)
        except Exception as exc:
            logger.exception("pipeline_crashed", error_type=type(exc).__name__)
            for code in (StageCode.CLONE, StageCode.BUILD, StageCode.UP):
                stage = stages[code]
                if stage.status in {StageStatus.WAITING, StageStatus.RUNNING}:
                    if not failed:
                        stage.status = StageStatus.FAILED
                        stage.error_excerpt = f"Не удалось подготовить виртуальную машину: {type(exc).__name__}"
                        failed = True
                        await self._publish_stage(submission, stage, "pipeline.stage_finished")
                    else:
                        stage.status = StageStatus.SKIPPED
            failed = True

        run.finished_at = self._clock.now()
        if failed and attempt.kind is SubmissionFormat.GITHUB:
            await self._detection_snapshot_missing(attempt)
        if failed:
            run.status = PipelineRunStatus.FAILED
            attempt.status = AttemptStatus.DEPLOY_FAILED
            if sandbox is not None:
                await self._destroy(sandbox)
        else:
            assert sandbox is not None
            run.status = PipelineRunStatus.SUCCEEDED
            attempt.status = AttemptStatus.REVIEWING
            sandbox.status = SandboxStatus.DEPLOYED
            sandbox.expires_at = self._clock.now() + timedelta(seconds=self._settings.sandbox_ttl_s)
        await self._uow.commit()
        logger.info("pipeline_finished", status=run.status.value)
        await notify_submission(self._events, submission, "pipeline.finished", {"status": run.status.value})
        await notify_submission(self._events, submission, "submission.status_changed", {"status": attempt.status.value})
        if not failed:
            await self._tasks.enqueue(START_REVIEW, attempt_id=str(attempt.id))

    async def _detection_snapshot_saved(self, attempt: SubmissionAttempt, submission: Submission) -> None:
        """Queue the AI-generation check on the saved commit. Its failure never stops the deployment."""
        try:
            await self._detection.snapshot_saved(attempt, submission)
        except Exception as exc:  # noqa: BLE001
            logger.warning("ai_detection_queue_failed", error_type=type(exc).__name__)

    async def _detection_snapshot_missing(self, attempt: SubmissionAttempt) -> None:
        try:
            await self._detection.snapshot_missing(attempt)
        except Exception as exc:  # noqa: BLE001
            logger.warning("ai_detection_mark_failed", error_type=type(exc).__name__)

    # --- sandbox for review and chat -------------------------------------------------------------

    async def ensure_deployed(
        self, attempt: SubmissionAttempt, on_status: StatusCallback | None = None
    ) -> Sandbox | None:
        """Return a live deployed sandbox, redeploying the checked commit if it expired (section 7.2)."""
        sandbox = await self._uow.sandboxes.active_for_attempt(attempt.id)
        if sandbox is not None and sandbox.status is SandboxStatus.DEPLOYED and sandbox.external_ref:
            if await self._provider.is_alive(self._ref(sandbox)):
                sandbox.expires_at = self._clock.now() + timedelta(seconds=self._settings.sandbox_ttl_s)
                await self._uow.commit()
                if on_status:
                    await on_status("ready")
                return sandbox
            sandbox.status = SandboxStatus.STOPPED
            await self._uow.commit()
        if not self._redeployable(attempt):
            return None
        submission = await self._uow.submissions.get(attempt.submission_id)
        assert submission is not None
        if on_status:
            await on_status("provisioning")
        fresh: Sandbox | None = None
        try:
            fresh, ref = await self._provision(attempt)
            if on_status:
                await on_status("deploying")
            async with await self._provider.connect(ref) as box:
                for code in (StageCode.CLONE, StageCode.BUILD, StageCode.UP):
                    stage = PipelineStage(run_id=uuid.UUID(int=0), code=code, position=0)
                    if not await self._execute_stage(
                        box, ref, attempt, submission, stage, pin_commit=True, persist=False
                    ):
                        raise StageFailedError(stage.error_excerpt or code.value)
        except Exception as exc:  # noqa: BLE001
            logger.warning("sandbox_redeploy_failed", attempt_id=str(attempt.id), error_type=type(exc).__name__)
            if fresh is not None:
                await self._destroy(fresh)
                await self._uow.commit()
            if on_status:
                await on_status("failed")
            return None
        fresh.status = SandboxStatus.DEPLOYED
        fresh.expires_at = self._clock.now() + timedelta(seconds=self._settings.sandbox_ttl_s)
        await self._uow.commit()
        if on_status:
            await on_status("ready")
        return fresh

    async def chat_sandbox(self, attempt: SubmissionAttempt) -> tuple[Sandbox, bool] | None:
        """The attempt's sandbox for the teacher chat and whether the project is running in it.

        Nothing is (re)deployed here: launching the selected version is the agent's own action (tool
        ``app_deploy`` → gateway ``POST /deploy``, section 7.3). A stopped or expired sandbox is reported as
        stopped; an attempt that never had a sandbox row gets a ``stopped`` placeholder, so the chat token can be
        bound to it. ``None`` — there is nothing to launch (no stored version of the work).
        """
        sandbox = await self._uow.sandboxes.latest_for_attempt(attempt.id)
        if sandbox is not None and sandbox.status is SandboxStatus.DEPLOYED and sandbox.external_ref:
            if await self._provider.is_alive(self._ref(sandbox)):
                sandbox.expires_at = self._clock.now() + timedelta(seconds=self._settings.sandbox_ttl_s)
                await self._uow.commit()
                return sandbox, True
            sandbox.status = SandboxStatus.STOPPED
            await self._uow.commit()
        if not self._redeployable(attempt):
            return None
        if sandbox is None:
            sandbox = Sandbox(attempt_id=attempt.id, provider=self._provider.kind, status=SandboxStatus.STOPPED)
            self._uow.sandboxes.add(sandbox)
            await self._uow.commit()
        return sandbox, False

    async def deploy_in_place(
        self, sandbox: Sandbox, attempt: SubmissionAttempt, on_status: StatusCallback | None = None
    ) -> DeployReport:
        """Launch the attempt's checked version from scratch inside the same sandbox record.

        The record keeps its id (the agent's token is bound to it); the VM and the project are recreated from
        the stored snapshot: the pinned commit for GitHub, the normalized archive for ZIP. Raises ``ConflictError``
        when there is nothing to launch or the sandbox is busy (deploy in progress, running automatic review).
        """
        if attempt.status is AttemptStatus.DEPLOYING:
            raise ConflictError("sandbox.deploy_in_progress", "Работа ещё разворачивается после сдачи")
        if not self._redeployable(attempt):
            raise ConflictError("sandbox.not_redeployable", "Нет сохранённой версии работы для запуска")
        if sandbox.status in {SandboxStatus.PROVISIONING, SandboxStatus.READY}:
            raise ConflictError("sandbox.deploy_in_progress", "Среда уже запускается")
        if await self._uow.review_runs.has_active(attempt.id):
            raise ConflictError("sandbox.busy", "Идёт автопроверка этой попытки: перезапуск среды прервал бы её")
        submission = await self._uow.submissions.get(attempt.submission_id)
        assert submission is not None
        started = time.monotonic()
        old = self._ref(sandbox) if sandbox.external_ref else None
        sandbox.status = SandboxStatus.PROVISIONING
        sandbox.external_ref = None
        await self._uow.commit()
        if on_status:
            await on_status("provisioning")
        if old is not None:
            try:
                await self._provider.destroy(old)
            except Exception as exc:  # noqa: BLE001 - a dead container must not block the new launch
                logger.warning("sandbox_destroy_failed", sandbox_id=str(sandbox.id), error_type=type(exc).__name__)
        logs: list[str] = []
        try:
            spec = SandboxSpec(
                attempt_id=attempt.id,
                sandbox_id=sandbox.id,
                cpus=self._settings.sandbox_cpus,
                memory_mb=self._settings.sandbox_memory_mb,
                disk_mb=self._settings.sandbox_disk_mb,
                ttl=timedelta(seconds=self._settings.sandbox_ttl_s),
                labels={"skillproof.attempt": str(attempt.id)},
            )
            ref = await self._provider.create(spec)
            sandbox.external_ref = ref.external_ref
            sandbox.workdir = ref.workdir
            sandbox.status = SandboxStatus.READY
            await self._uow.commit()
            if on_status:
                await on_status("deploying")
            async with await self._provider.connect(ref) as box:
                for code in (StageCode.CLONE, StageCode.BUILD, StageCode.UP):
                    stage = PipelineStage(run_id=uuid.UUID(int=0), code=code, position=0)
                    ok = await self._execute_stage(box, ref, attempt, submission, stage, pin_commit=True, persist=False)
                    logs.append(stage.log_tail or "")
                    if not ok:
                        raise StageFailedError(stage.error_excerpt or code.value)
                ps = await box.exec(["docker", "compose", "ps", "--format", "json"], cwd=ref.workdir, timeout_s=30)
                services = [
                    str(s.get("Service") or s.get("Name"))
                    for s in parse_compose_ps(ps.stdout)
                    if s.get("State") == "running"
                ]
        except Exception as exc:
            logger.warning("sandbox_deploy_failed", sandbox_id=str(sandbox.id), error_type=type(exc).__name__)
            if sandbox.external_ref:
                await self._destroy(sandbox)
            sandbox.status = SandboxStatus.FAILED
            await self._uow.commit()
            if on_status:
                await on_status("failed")
            reason = exc.reason if isinstance(exc, StageFailedError) else type(exc).__name__
            duration_ms = int((time.monotonic() - started) * 1000)
            raise DeployFailedError(reason, "\n".join(logs)[-3000:], duration_ms) from exc
        sandbox.status = SandboxStatus.DEPLOYED
        sandbox.expires_at = self._clock.now() + timedelta(seconds=self._settings.sandbox_ttl_s)
        await self._uow.commit()
        if on_status:
            await on_status("ready")
        return DeployReport(
            sandbox_id=sandbox.id,
            attempt_id=attempt.id,
            attempt_number=attempt.number,
            version=await self.version_label(attempt),
            services=services,
            log_tail="\n".join(logs)[-3000:],
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    def ref_of(self, sandbox: Sandbox) -> SandboxRef:
        return self._ref(sandbox)

    @staticmethod
    def _redeployable(attempt: SubmissionAttempt) -> bool:
        return (attempt.repo_url is not None and attempt.commit_sha is not None) or (
            attempt.kind is SubmissionFormat.ARCHIVE and attempt.archive_file_id is not None
        )

    async def version_label(self, attempt: SubmissionAttempt) -> str:
        if attempt.kind is SubmissionFormat.ARCHIVE and attempt.archive_file_id is not None:
            stored = await self._uow.files.get(attempt.archive_file_id)
            return f"archive sha256 {stored.sha256}" if stored else "archive"
        return f"commit {attempt.commit_sha}"

    # --- internals -------------------------------------------------------------------------------

    def _ref(self, sandbox: Sandbox) -> SandboxRef:
        assert sandbox.external_ref is not None
        return SandboxRef(
            provider=sandbox.provider,
            external_ref=sandbox.external_ref,
            workdir=sandbox.workdir or self._settings.sandbox_workdir,
        )

    async def _provision(self, attempt: SubmissionAttempt) -> tuple[Sandbox, SandboxRef]:
        previous = await self._uow.sandboxes.active_for_attempt(attempt.id)
        if previous is not None:
            await self._destroy(previous)
        sandbox = Sandbox(attempt_id=attempt.id, provider=self._provider.kind)
        self._uow.sandboxes.add(sandbox)
        await self._uow.commit()
        spec = SandboxSpec(
            attempt_id=attempt.id,
            sandbox_id=sandbox.id,
            cpus=self._settings.sandbox_cpus,
            memory_mb=self._settings.sandbox_memory_mb,
            disk_mb=self._settings.sandbox_disk_mb,
            ttl=timedelta(seconds=self._settings.sandbox_ttl_s),
            labels={"skillproof.attempt": str(attempt.id)},
        )
        try:
            ref = await self._provider.create(spec)
        except Exception:
            sandbox.status = SandboxStatus.FAILED
            await self._uow.commit()
            raise
        sandbox.external_ref = ref.external_ref
        sandbox.workdir = ref.workdir
        sandbox.status = SandboxStatus.READY
        sandbox.expires_at = self._clock.now() + timedelta(seconds=self._settings.sandbox_ttl_s)
        await self._uow.commit()
        structlog.contextvars.bind_contextvars(sandbox_id=str(sandbox.id))
        return sandbox, ref

    async def _destroy(self, sandbox: Sandbox) -> None:
        if sandbox.external_ref:
            try:
                await self._provider.destroy(self._ref(sandbox))
            except Exception as exc:  # noqa: BLE001
                logger.warning("sandbox_destroy_failed", sandbox_id=str(sandbox.id), error_type=type(exc).__name__)
        sandbox.status = SandboxStatus.STOPPED
        logger.info("sandbox_destroyed", sandbox_id=str(sandbox.id))

    async def _publish_stage(self, submission: Submission, stage: PipelineStage, event: str) -> None:
        await notify_submission(
            self._events,
            submission,
            event,
            {"stage": stage.code.value, "status": stage.status.value, "duration_ms": stage.duration_ms},
            row_changed=False,
        )

    async def _execute_stage(
        self,
        box: SandboxConn,
        ref: SandboxRef,
        attempt: SubmissionAttempt,
        submission: Submission,
        stage: PipelineStage,
        *,
        pin_commit: bool,
        persist: bool = True,
    ) -> bool:
        async def publish_lines(lines: list[str]) -> None:
            if persist:
                await notify_submission(
                    self._events,
                    submission,
                    "pipeline.log",
                    {"stage": stage.code.value, "lines": lines},
                    row_changed=False,
                )

        log = StageLog(publish=publish_lines)
        stage.status = StageStatus.RUNNING
        if persist:
            await self._uow.commit()
            await self._publish_stage(submission, stage, "pipeline.stage_started")
        started = time.monotonic()
        try:
            if stage.code is StageCode.CLONE and attempt.kind is SubmissionFormat.ARCHIVE:
                await self._unpack(box, ref, attempt, log, persist=persist)
            elif stage.code is StageCode.CLONE:
                await self._clone(box, ref, attempt, log, pin_commit=pin_commit, persist=persist)
            elif stage.code is StageCode.BUILD:
                await self._command(box, ref, log, ["docker", "compose", "build"], self._settings.build_timeout_s)
            else:
                await self._up(box, ref, log)
            stage.status = StageStatus.OK
        except StageFailedError as exc:
            await log.line(f"✗ {exc.reason}")
            stage.status = StageStatus.FAILED
            stage.error_excerpt = log.tail(ERROR_EXCERPT_LINES)
        await log.flush()
        stage.duration_ms = int((time.monotonic() - started) * 1000)
        stage.log_tail = log.tail(LOG_TAIL_LINES)
        if persist:
            stage.log_file_id = await self._save_log(stage, "\n".join(log.lines))
            await self._uow.commit()
            await self._publish_stage(submission, stage, "pipeline.stage_finished")
            logger.info("pipeline_stage_finished", stage=stage.code.value, status=stage.status.value)
        return stage.status is StageStatus.OK

    async def _command(
        self,
        box: SandboxConn,
        ref: SandboxRef,
        log: StageLog,
        cmd: list[str],
        timeout_s: float,
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
    ) -> str:
        await log.line(f"$ {shlex.join(cmd)}")
        result = await box.exec(cmd, cwd=cwd or ref.workdir, env=env, timeout_s=timeout_s, on_output=log.write)
        await log.flush()
        if result.timed_out:
            raise StageFailedError(f"Превышено время выполнения ({int(timeout_s)} с)")
        if result.exit_code != 0:
            raise StageFailedError(f"Команда завершилась с кодом {result.exit_code}")
        return result.stdout

    async def _clone(
        self,
        box: SandboxConn,
        ref: SandboxRef,
        attempt: SubmissionAttempt,
        log: StageLog,
        *,
        pin_commit: bool,
        persist: bool,
    ) -> None:
        assert attempt.repo_url is not None
        timeout = self._settings.clone_timeout_s
        parent = ref.workdir.rsplit("/", 1)[0] or "/"
        await box.exec(["rm", "-rf", ref.workdir], cwd=parent, timeout_s=60)
        await box.exec(["mkdir", "-p", parent], cwd="/", timeout_s=30)
        await self._command(
            box,
            ref,
            log,
            ["git", "clone", "--depth", "1", attempt.repo_url, ref.workdir],
            timeout,
            cwd=parent,
            env=GIT_ENV,
        )
        if pin_commit and attempt.commit_sha:
            await self._command(
                box, ref, log, ["git", "fetch", "--depth", "1", "origin", attempt.commit_sha], timeout, env=GIT_ENV
            )
            await self._command(box, ref, log, ["git", "checkout", "--quiet", attempt.commit_sha], timeout)
            return
        head = await box.exec(["git", "rev-parse", "HEAD"], cwd=ref.workdir, timeout_s=30)
        commit_sha = head.stdout.strip()
        if head.exit_code != 0 or not commit_sha:
            raise StageFailedError("Не удалось определить коммит")
        await log.line(f"commit {commit_sha}")
        await self._command(box, ref, log, ["git", "archive", "--format=zip", "-o", ARCHIVE_PATH, "HEAD"], timeout)
        limit = self._settings.max_repo_archive_mb * 1024 * 1024
        data = await box.get_file(ARCHIVE_PATH, max_bytes=limit + 1)
        if len(data) > limit:
            raise StageFailedError(f"Архив репозитория больше {self._settings.max_repo_archive_mb} МБ")
        if persist:
            stored = StoredFile(
                id=new_id(),
                bucket=self._settings.s3_bucket_submissions,
                object_key=f"archives/{attempt.id}/{commit_sha}.zip",
                original_name=f"{attempt.repo_url.rsplit('/', 1)[-1]}-{commit_sha[:7]}.zip",
                content_type="application/zip",
                size_bytes=len(data),
                sha256=_sha256(data),
                kind=FileKind.SUBMISSION_ARCHIVE,
                uploaded_by=None,
            )
            await self._storage.put(stored.bucket, stored.object_key, data, stored.content_type)
            self._uow.files.add(stored)
            await self._uow.flush()
            attempt.commit_sha = commit_sha
            attempt.archive_file_id = stored.id
        await log.line(f"archive {len(data)} bytes")

    async def _unpack(
        self, box: SandboxConn, ref: SandboxRef, attempt: SubmissionAttempt, log: StageLog, *, persist: bool
    ) -> None:
        """Put the student's uploaded ZIP into the sandbox working directory.

        The first run validates the upload again, strips a wrapping folder and stores the normalized archive as the
        attempt's ``archive_file_id`` (the version of the sources). Redeploys unpack exactly that stored archive.
        """
        source_id = attempt.archive_file_id if not persist and attempt.archive_file_id else attempt.file_id
        source = await self._uow.files.get(source_id) if source_id else None
        if source is None:
            raise StageFailedError("Архив работы не найден")
        raw = await self._storage.get(source.bucket, source.object_key)
        await log.line(f"archive {source.original_name} sha256 {source.sha256}")
        try:
            data, summary = normalize_archive(raw, archive_limits(self._settings))
        except ValidationError as exc:
            raise StageFailedError(exc.detail) from exc
        await log.line(f"files {len(summary.files)}, unpacked {summary.unpacked_bytes} bytes")
        if summary.root_prefix:
            await log.line(f"root folder {summary.root_prefix} stripped")
        for name in summary.files[:40]:
            await log.line(f"  {name}")
        if len(summary.files) > 40:
            await log.line(f"  … и ещё {len(summary.files) - 40}")
        parent = ref.workdir.rsplit("/", 1)[0] or "/"
        await box.exec(["rm", "-rf", ref.workdir, ARCHIVE_PATH], cwd="/", timeout_s=60)
        await box.exec(["mkdir", "-p", parent, ref.workdir], cwd="/", timeout_s=30)
        await box.put_file(ARCHIVE_PATH, data)
        await self._command(
            box, ref, log, ["unzip", "-q", "-o", ARCHIVE_PATH, "-d", ref.workdir], self._settings.clone_timeout_s
        )
        if persist and attempt.archive_file_id is None:
            digest = _sha256(data)
            stored = StoredFile(
                id=new_id(),
                bucket=self._settings.s3_bucket_submissions,
                object_key=f"archives/{attempt.id}/{digest}.zip",
                original_name=source.original_name,
                content_type="application/zip",
                size_bytes=len(data),
                sha256=digest,
                kind=FileKind.SUBMISSION_ARCHIVE,
                uploaded_by=None,
            )
            await self._storage.put(stored.bucket, stored.object_key, data, stored.content_type)
            self._uow.files.add(stored)
            await self._uow.flush()
            attempt.archive_file_id = stored.id
            await log.line(f"sources version sha256 {digest}")

    async def _up(self, box: SandboxConn, ref: SandboxRef, log: StageLog) -> None:
        timeout = self._settings.up_timeout_s
        deadline = time.monotonic() + timeout
        await self._command(box, ref, log, ["docker", "compose", "up", "-d"], timeout)
        while True:
            ps = await box.exec(["docker", "compose", "ps", "-a", "--format", "json"], cwd=ref.workdir, timeout_s=30)
            services = parse_compose_ps(ps.stdout)
            failed = [s for s in services if s.get("State") == "exited" and int(s.get("ExitCode") or 0) != 0]
            failed += [s for s in services if s.get("Health") == "unhealthy"]
            if failed:
                names = ", ".join(str(s.get("Service") or s.get("Name")) for s in failed)
                logs = await box.exec(
                    ["docker", "compose", "logs", "--no-color", "--tail", "40"], cwd=ref.workdir, timeout_s=30
                )
                for line in logs.stdout.splitlines()[-40:]:
                    await log.line(line)
                raise StageFailedError(f"Сервисы не запустились: {names}")
            running = [s for s in services if s.get("State") == "running" and s.get("Health") in {None, "", "healthy"}]
            done = [s for s in services if s.get("State") == "exited" and int(s.get("ExitCode") or 0) == 0]
            if services and len(running) + len(done) == len(services):
                await log.line(f"Все сервисы запущены: {len(running)}")
                return
            if time.monotonic() > deadline:
                raise StageFailedError(f"Сервисы не перешли в running/healthy за {timeout} с")
            await asyncio.sleep(2)

    async def _save_log(self, stage: PipelineStage, content: str) -> uuid.UUID:
        data = content.encode()
        stored = StoredFile(
            id=new_id(),
            bucket=self._settings.s3_bucket_logs,
            object_key=f"pipeline/{stage.run_id}/{stage.code.value}.log",
            original_name=f"{stage.code.value}.log",
            content_type="text/plain",
            size_bytes=len(data),
            sha256=_sha256(data),
            kind=FileKind.PIPELINE_LOG,
            uploaded_by=None,
        )
        await self._storage.put(stored.bucket, stored.object_key, data, stored.content_type)
        self._uow.files.add(stored)
        await self._uow.flush()
        return stored.id


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
