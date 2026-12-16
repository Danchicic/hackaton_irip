"""In-memory fakes of external interfaces for API tests."""

import dataclasses
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from datetime import timedelta
from typing import Any

from skillproof.application.dto.agents import (
    AgentChatMessage,
    AgentEvent,
    AgentRunState,
    AssignmentChatInput,
    DocumentInspection,
    FileLink,
    MemoryRuleData,
    PreferenceData,
    ProfileUpdateInput,
    QuestionsGenerateInput,
    ReviewInput,
    SubmissionChatInput,
)
from skillproof.application.dto.detection import (
    CodeDetectionResult,
    CodeFileInput,
    DetectorFileResult,
    DetectorHealth,
    TextDetectionResult,
)
from skillproof.application.interfaces.agents import AgentClient, AgentSessionNotFoundError
from skillproof.application.interfaces.code_hosting import CodeHostingChecker
from skillproof.application.interfaces.detector import DetectorClient, DetectorError
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.sandbox import (
    ExecResult,
    OutputCallback,
    Sandbox,
    SandboxProvider,
    SandboxRef,
    SandboxSpec,
)
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.tasks import TaskQueue
from skillproof.domain.common.errors import ExternalServiceError, NotFoundError
from skillproof.domain.submissions.entities import SandboxProviderKind


class InMemoryStorage(FileStorage):
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    async def put(self, bucket: str, key: str, data: bytes, content_type: str) -> None:
        self.objects[(bucket, key)] = data

    async def get(self, bucket: str, key: str) -> bytes:
        return self.objects[(bucket, key)]

    async def delete(self, bucket: str, key: str) -> None:
        self.objects.pop((bucket, key), None)

    async def presigned_url(
        self, bucket: str, key: str, ttl: timedelta, *, filename: str | None = None, public: bool
    ) -> str:
        return f"http://storage.test/{bucket}/{key}"


class RecordingTaskQueue(TaskQueue):
    def __init__(self) -> None:
        self.tasks: list[tuple[str, dict[str, Any]]] = []

    async def enqueue(self, task_name: str, **kwargs: Any) -> None:
        self.tasks.append((task_name, kwargs))


class RecordingEventPublisher(EventPublisher):
    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict[str, Any]]] = []

    async def publish(self, channel: str, event: str, data: dict[str, Any]) -> None:
        self.events.append((channel, event, data))


class PublicRepositories(CodeHostingChecker):
    async def is_public_repository(self, owner: str, repo: str) -> bool | None:
        return True


class StubAgentClient(AgentClient):
    """Only what API tests touch. Streams and reviews answer from a script; without one the agent
    service is reported as unavailable. Sessions are tracked like the real service does: an unknown
    session answers ``AgentSessionNotFoundError``."""

    def __init__(self) -> None:
        self.sessions: set[str] = set()
        self.script: list[AgentEvent] | None = None
        self.streamed: list[tuple[str, str]] = []
        self.review_result: AgentRunState | None = None
        self.runs: dict[str, AgentRunState] = {}
        self.profile_updates: list[tuple[str, ProfileUpdateInput]] = []
        self.preferences: dict[str, tuple[uuid.UUID, PreferenceData]] = {}
        self.documents: dict[str, DocumentInspection] = {}  # by sha256
        self.submission_inputs: list[SubmissionChatInput] = []

    def _down(self) -> ExternalServiceError:
        return ExternalServiceError("agents.unavailable", "stub")

    def _session(self) -> str:
        session_id = str(uuid.uuid4())
        self.sessions.add(session_id)
        return session_id

    def _check(self, session_id: str) -> None:
        if session_id not in self.sessions:
            raise AgentSessionNotFoundError

    async def create_assignment_chat(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, v: uuid.UUID) -> str:
        return self._session()

    async def _stream(self, session_id: str, key: str) -> AsyncIterator[AgentEvent]:
        self._check(session_id)
        self.streamed.append((session_id, key))
        if self.script is None:
            raise self._down()
        for event in self.script:
            yield event

    def stream_assignment_message(self, s: str, p: AssignmentChatInput, k: str) -> AsyncIterator[AgentEvent]:
        return self._stream(s, k)

    def stream_assignment_questions(self, s: str, p: QuestionsGenerateInput, k: str) -> AsyncIterator[AgentEvent]:
        return self._stream(s, k)

    async def assignment_chat_messages(self, session_id: str) -> list[AgentChatMessage]:
        self._check(session_id)
        return []

    async def start_review(self, payload: ReviewInput, idempotency_key: str) -> str:
        if self.review_result is None:
            raise self._down()
        run_id = str(uuid.uuid4())
        self.runs[run_id] = self.review_result
        return run_id

    async def generate_individual_questions(self, review_run_id: str, idempotency_key: str) -> str:
        raise self._down()

    async def get_run(self, run_id: str) -> AgentRunState:
        if run_id in self.runs:
            return self.runs[run_id]
        raise self._down()

    async def create_submission_chat(self, attempt_id: uuid.UUID, review_run_id: str | None) -> str:
        return self._session()

    def stream_submission_message(self, s: str, p: SubmissionChatInput, k: str) -> AsyncIterator[AgentEvent]:
        self.submission_inputs.append(p)
        return self._stream(s, k)

    async def submission_chat_messages(self, session_id: str) -> list[AgentChatMessage]:
        self._check(session_id)
        return []

    async def list_memory_rules(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> list[MemoryRuleData]:
        return []

    async def create_memory_rule(
        self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, text: str, source_ref: str | None
    ) -> MemoryRuleData:
        return MemoryRuleData(id=str(uuid.uuid4()), teacher_id=teacher_id, discipline_id=discipline_id, text=text)

    async def update_memory_rule(
        self, rule_id: str, teacher_id: uuid.UUID, discipline_id: uuid.UUID, text: str
    ) -> MemoryRuleData:
        return MemoryRuleData(id=rule_id, teacher_id=teacher_id, discipline_id=discipline_id, text=text)

    async def delete_memory_rule(self, rule_id: str, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> None:
        return None

    async def start_profile_update(self, payload: ProfileUpdateInput, idempotency_key: str) -> str:
        self.profile_updates.append((idempotency_key, payload))
        return str(uuid.uuid5(uuid.NAMESPACE_URL, idempotency_key))

    async def list_preferences(self, teacher_id: uuid.UUID, discipline_ids: list[uuid.UUID]) -> list[PreferenceData]:
        allowed = {str(d) for d in discipline_ids}
        return [
            p
            for owner, p in self.preferences.values()
            if owner == teacher_id and (p.scope == "general" or (p.discipline_id or "") in allowed)
        ]

    async def update_preference(
        self, teacher_id: uuid.UUID, preference_id: str, changes: dict[str, str]
    ) -> PreferenceData:
        owner, current = self.preferences.get(preference_id, (None, None))
        if owner != teacher_id or current is None:
            raise NotFoundError("agents.not_found", "Объект в сервисе агентов не найден")
        updated = dataclasses.replace(current, **changes, edited_by_teacher=True, version=current.version + 1)
        self.preferences[preference_id] = (teacher_id, updated)
        return updated

    async def delete_preference(self, teacher_id: uuid.UUID, preference_id: str) -> None:
        owner, _ = self.preferences.get(preference_id, (None, None))
        if owner != teacher_id:
            raise NotFoundError("agents.not_found", "Объект в сервисе агентов не найден")
        del self.preferences[preference_id]

    async def inspect_document(self, document: FileLink) -> DocumentInspection:
        return self.documents.get(document.sha256, DocumentInspection(page_count=1, text=""))


class FakeDetectorClient(DetectorClient):
    """Controlled detector outputs: arithmetic, states and failures without model weights."""

    MODEL = "fake/detector"
    REVISION = "0" * 40

    def __init__(self) -> None:
        self.probability: object = 0.5
        self.errors: list[DetectorError] = []  # raised one by one before answering
        self.calls: list[tuple[str, object]] = []
        self.during: Callable[[], Awaitable[None]] | None = None  # runs inside the call (stale-write tests)
        self.text_truncated = False

    def reset(self) -> None:
        self.__init__()  # type: ignore[misc]

    async def _enter(self, kind: str, payload: object) -> None:
        self.calls.append((kind, payload))
        if self.during is not None:
            hook, self.during = self.during, None
            await hook()
        if self.errors:
            raise self.errors.pop(0)

    async def detect_code(self, files: list[CodeFileInput]) -> CodeDetectionResult:
        await self._enter("code", files)
        return CodeDetectionResult(
            probability=self.probability,  # type: ignore[arg-type]
            model_id=self.MODEL,
            revision=self.REVISION,
            algorithm_version="fake-agg-1",
            tokens=sum(len(f.content.split()) for f in files),
            windows=len(files),
            files=[DetectorFileResult(f.path, f.language, len(f.content.split()), 1, 0.5) for f in files],
        )

    async def detect_text(self, text: str) -> TextDetectionResult:
        await self._enter("text", text)
        used = len(text) // 2 if self.text_truncated else len(text)
        return TextDetectionResult(
            probability=self.probability,  # type: ignore[arg-type]
            model_id=self.MODEL,
            revision=self.REVISION,
            algorithm_version="fake-agg-1",
            chars_in=len(text),
            chars_used=used,
            tokens_total=len(text.split()),
            tokens_used=len(text.split()),
            windows=1,
            truncated=self.text_truncated,
            truncation_reason="max_windows" if self.text_truncated else None,
        )

    async def health(self, kind: object) -> DetectorHealth:
        return DetectorHealth(status="ready", model_id=self.MODEL, revision=self.REVISION)


class FakeSandbox(Sandbox):
    """Every command succeeds; ``docker compose ps`` reports one running service."""

    def __init__(self, provider: FakeSandboxProvider, ref: SandboxRef) -> None:
        self._provider = provider
        self._ref = ref

    async def exec(
        self,
        cmd: Sequence[str],
        *,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout_s: float,
        on_output: OutputCallback | None = None,
        max_output_bytes: int = 256 * 1024,
    ) -> ExecResult:
        self._provider.commands.append((self._ref.external_ref, list(cmd)))
        stdout = ""
        if list(cmd[:3]) == ["docker", "compose", "ps"]:
            stdout = '[{"Service": "api", "Name": "lab-api-1", "State": "running", "Health": ""}]'
        if list(cmd[:3]) == ["docker", "compose", "build"] and self._provider.fail_build:
            return ExecResult(exit_code=1, stdout="", stderr="build failed: synthetic error", duration_ms=1)
        return ExecResult(exit_code=0, stdout=stdout, stderr="", duration_ms=1)

    async def put_file(self, path: str, data: bytes) -> None:
        return None

    async def get_file(self, path: str, *, max_bytes: int) -> bytes:
        return b""

    async def close(self) -> None:
        return None


class FakeSandboxProvider(SandboxProvider):
    """Sandboxes without Docker: tests switch liveness and build failures and read what was created."""

    kind = SandboxProviderKind.LOCAL_DOCKER

    def __init__(self) -> None:
        self.created: list[SandboxSpec] = []
        self.destroyed: list[str] = []
        self.dead: set[str] = set()
        self.commands: list[tuple[str, list[str]]] = []
        self.fail_build = False

    async def create(self, spec: SandboxSpec) -> SandboxRef:
        self.created.append(spec)
        return SandboxRef(self.kind, f"fake-{spec.sandbox_id}-{len(self.created)}", "/workspace/repo")

    async def connect(self, ref: SandboxRef) -> Sandbox:
        return FakeSandbox(self, ref)

    async def destroy(self, ref: SandboxRef) -> None:
        self.destroyed.append(ref.external_ref)

    async def is_alive(self, ref: SandboxRef) -> bool:
        return ref.external_ref not in self.dead and ref.external_ref not in self.destroyed
