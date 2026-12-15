"""In-memory fakes of external interfaces for API tests."""

import dataclasses
import uuid
from collections.abc import AsyncIterator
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
from skillproof.application.interfaces.agents import AgentClient, AgentSessionNotFoundError
from skillproof.application.interfaces.code_hosting import CodeHostingChecker
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.tasks import TaskQueue
from skillproof.domain.common.errors import ExternalServiceError, NotFoundError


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
        return DocumentInspection(page_count=1, text="")
