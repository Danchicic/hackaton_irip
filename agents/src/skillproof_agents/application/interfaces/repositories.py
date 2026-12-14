"""Repository interfaces over the service database."""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from skillproof_agents.application.documents.models import ParsedDocument
from skillproof_agents.domain.chat import ChatMessage, ChatSession
from skillproof_agents.domain.memory import MemoryRule
from skillproof_agents.domain.runs import AgentName, AgentRun, RunError, RunStatus
from skillproof_agents.domain.tools import Evidence, ToolCall, ToolCallStatus


class RunRepository(ABC):
    @abstractmethod
    async def add(self, run: AgentRun) -> None:
        """Insert a run. Raises DuplicateRunError on (agent, idempotency_key) clash."""

    @abstractmethod
    async def get(self, run_id: UUID) -> AgentRun | None: ...

    @abstractmethod
    async def get_by_key(self, agent: AgentName, idempotency_key: str) -> AgentRun | None: ...

    @abstractmethod
    async def mark_running(self, run_id: UUID, *, prompt_version: str, model: str) -> None: ...

    @abstractmethod
    async def finish(
        self,
        run_id: UUID,
        *,
        status: RunStatus,
        result: dict[str, Any] | None,
        events: list[dict[str, Any]] | None,
        partial_reason: str | None,
        error: RunError | None,
    ) -> None: ...

    @abstractmethod
    async def update_input(self, run_id: UUID, input: dict[str, Any]) -> None: ...

    @abstractmethod
    async def fail_unfinished_chat_runs(self, reason: RunError) -> list[UUID]: ...

    @abstractmethod
    async def list_for_session(self, session_id: UUID) -> Sequence[AgentRun]: ...


class ChatRepository(ABC):
    @abstractmethod
    async def add_session(self, session: ChatSession) -> None: ...

    @abstractmethod
    async def get_session(self, session_id: UUID) -> ChatSession | None: ...

    @abstractmethod
    async def add_message(self, message: ChatMessage) -> None: ...

    @abstractmethod
    async def list_messages(self, session_id: UUID) -> Sequence[ChatMessage]: ...

    @abstractmethod
    async def get_message_by_run(self, run_id: UUID) -> ChatMessage | None:
        """Assistant message produced by the run."""


class ToolCallRepository(ABC):
    @abstractmethod
    async def add(self, call: ToolCall) -> None: ...

    @abstractmethod
    async def finish(
        self,
        call_id: UUID,
        *,
        status: ToolCallStatus,
        result: dict[str, Any] | None,
        error: str | None,
        finished_at: datetime,
        duration_ms: int,
    ) -> None: ...

    @abstractmethod
    async def list_for_run(self, run_id: UUID) -> Sequence[ToolCall]: ...

    @abstractmethod
    async def set_status(self, call_id: UUID, status: ToolCallStatus, error: str) -> None: ...


class EvidenceRepository(ABC):
    @abstractmethod
    async def add(self, evidence: Evidence) -> None: ...

    @abstractmethod
    async def list_for_runs(self, run_ids: Sequence[UUID]) -> Sequence[Evidence]: ...


class MemoryRuleRepository(ABC):
    @abstractmethod
    async def add(self, rule: MemoryRule) -> None: ...

    @abstractmethod
    async def get(self, rule_id: UUID) -> MemoryRule | None: ...

    @abstractmethod
    async def get_by_source_ref(self, teacher_id: str, discipline_id: str, source_ref: str) -> MemoryRule | None: ...

    @abstractmethod
    async def list(
        self, teacher_id: str, discipline_id: str, *, include_inactive: bool = False, limit: int = 200
    ) -> Sequence[MemoryRule]: ...

    @abstractmethod
    async def get_many(self, rule_ids: Sequence[UUID]) -> Sequence[MemoryRule]: ...

    @abstractmethod
    async def update(self, rule: MemoryRule) -> None: ...

    @abstractmethod
    async def delete(self, rule_id: UUID) -> None: ...

    @abstractmethod
    async def set_indexed_version(self, rule_id: UUID, version: int) -> None: ...

    @abstractmethod
    async def list_needing_index(self, limit: int = 100) -> Sequence[MemoryRule]: ...

    @abstractmethod
    async def list_all_active(self) -> Sequence[MemoryRule]: ...


class DocumentCacheRepository(ABC):
    @abstractmethod
    async def get(self, sha256: str) -> ParsedDocument | None: ...

    @abstractmethod
    async def put(self, document: ParsedDocument) -> None: ...
