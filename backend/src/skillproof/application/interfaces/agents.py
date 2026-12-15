import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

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
from skillproof.domain.common.errors import NotFoundError


class AgentSessionNotFoundError(NotFoundError):
    """The agent service does not know the chat session (demo data from the fake client, agents DB reset)."""

    default_code = "agents.session.not_found"


class AgentClient(ABC):
    """Client of the agent service. Every run-creating call takes an idempotency key (section 8)."""

    @abstractmethod
    async def create_assignment_chat(
        self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, assignment_version_id: uuid.UUID
    ) -> str: ...

    @abstractmethod
    def stream_assignment_message(
        self, session_id: str, payload: AssignmentChatInput, idempotency_key: str
    ) -> AsyncIterator[AgentEvent]: ...

    @abstractmethod
    def stream_assignment_questions(
        self, session_id: str, payload: QuestionsGenerateInput, idempotency_key: str
    ) -> AsyncIterator[AgentEvent]: ...

    @abstractmethod
    async def assignment_chat_messages(self, session_id: str) -> list[AgentChatMessage]: ...

    @abstractmethod
    async def start_review(self, payload: ReviewInput, idempotency_key: str) -> str:
        """Return the agent ``run_id`` (``202``)."""

    @abstractmethod
    async def generate_individual_questions(self, review_run_id: str, idempotency_key: str) -> str: ...

    @abstractmethod
    async def get_run(self, run_id: str) -> AgentRunState: ...

    @abstractmethod
    async def create_submission_chat(self, attempt_id: uuid.UUID, review_run_id: str | None) -> str: ...

    @abstractmethod
    def stream_submission_message(
        self, session_id: str, payload: SubmissionChatInput, idempotency_key: str
    ) -> AsyncIterator[AgentEvent]: ...

    @abstractmethod
    async def submission_chat_messages(self, session_id: str) -> list[AgentChatMessage]: ...

    @abstractmethod
    async def list_memory_rules(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> list[MemoryRuleData]: ...

    @abstractmethod
    async def create_memory_rule(
        self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, text: str, source_ref: str | None
    ) -> MemoryRuleData: ...

    @abstractmethod
    async def update_memory_rule(
        self, rule_id: str, teacher_id: uuid.UUID, discipline_id: uuid.UUID, text: str
    ) -> MemoryRuleData: ...

    @abstractmethod
    async def delete_memory_rule(self, rule_id: str, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> None: ...

    @abstractmethod
    async def start_profile_update(self, payload: ProfileUpdateInput, idempotency_key: str) -> str:
        """POST /profile/updates: queued background run; returns run_id."""

    @abstractmethod
    async def list_preferences(
        self, teacher_id: uuid.UUID, discipline_ids: list[uuid.UUID]
    ) -> list[PreferenceData]: ...

    @abstractmethod
    async def update_preference(
        self, teacher_id: uuid.UUID, preference_id: str, changes: dict[str, str]
    ) -> PreferenceData: ...

    @abstractmethod
    async def delete_preference(self, teacher_id: uuid.UUID, preference_id: str) -> None: ...

    @abstractmethod
    async def inspect_document(self, document: FileLink) -> DocumentInspection: ...
