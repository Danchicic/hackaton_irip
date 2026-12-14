"""SQLAlchemy implementations of the repository interfaces."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from skillproof_agents.application.documents.models import OutlineSection, ParsedDocument
from skillproof_agents.application.interfaces.repositories import (
    ChatRepository,
    DocumentCacheRepository,
    EvidenceRepository,
    MemoryRuleRepository,
    RunRepository,
    ToolCallRepository,
)
from skillproof_agents.domain.chat import ChatKind, ChatMessage, ChatRole, ChatSession
from skillproof_agents.domain.errors import DuplicateRunError
from skillproof_agents.domain.memory import MemoryRule
from skillproof_agents.domain.runs import (
    CHAT_OPERATIONS,
    AgentName,
    AgentRun,
    RunError,
    RunOperation,
    RunStatus,
)
from skillproof_agents.domain.tools import (
    Evidence,
    EvidenceKind,
    ToolCall,
    ToolCallStatus,
    ToolEffect,
)
from skillproof_agents.infrastructure.db.models import (
    AgentRunRow,
    ChatMessageRow,
    ChatSessionRow,
    DocumentCacheRow,
    EvidenceRow,
    TeacherMemoryRuleRow,
    ToolCallRow,
)


def run_from_row(row: AgentRunRow) -> AgentRun:
    return AgentRun(
        id=row.id,
        agent=AgentName(row.agent),
        operation=RunOperation(row.operation),
        idempotency_key=row.idempotency_key,
        status=RunStatus(row.status),
        input=row.input,
        created_at=row.created_at,
        session_id=row.session_id,
        result=row.result,
        events=row.events,
        error=RunError(row.error_code, row.error_message or "") if row.error_code else None,
        partial_reason=row.partial_reason,
        lease_owner=row.lease_owner,
        lease_expires_at=row.lease_expires_at,
        recovery_count=row.recovery_count,
        prompt_version=row.prompt_version,
        model=row.model,
        started_at=row.started_at,
        finished_at=row.finished_at,
        context=row.context or {},
    )


class SqlRunRepository(RunRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, run: AgentRun) -> None:
        self._s.add(
            AgentRunRow(
                id=run.id,
                agent=run.agent.value,
                operation=run.operation.value,
                idempotency_key=run.idempotency_key,
                session_id=run.session_id,
                status=run.status.value,
                input=run.input,
                context=run.context,
                recovery_count=0,
                created_at=run.created_at,
                started_at=run.started_at,
            )
        )
        try:
            await self._s.flush()
        except IntegrityError as exc:
            await self._s.rollback()
            raise DuplicateRunError("run with this idempotency key exists") from exc

    async def get(self, run_id: UUID) -> AgentRun | None:
        row = await self._s.get(AgentRunRow, run_id, populate_existing=True)
        return run_from_row(row) if row else None

    async def get_by_key(self, agent: AgentName, idempotency_key: str) -> AgentRun | None:
        row = await self._s.scalar(
            select(AgentRunRow).where(AgentRunRow.agent == agent.value, AgentRunRow.idempotency_key == idempotency_key)
        )
        return run_from_row(row) if row else None

    async def mark_running(self, run_id: UUID, *, prompt_version: str, model: str) -> None:
        await self._s.execute(
            update(AgentRunRow).where(AgentRunRow.id == run_id).values(prompt_version=prompt_version, model=model)
        )

    async def finish(
        self,
        run_id: UUID,
        *,
        status: RunStatus,
        result: dict[str, Any] | None,
        events: list[dict[str, Any]] | None,
        partial_reason: str | None,
        error: RunError | None,
    ) -> None:
        await self._s.execute(
            update(AgentRunRow)
            .where(AgentRunRow.id == run_id)
            .values(
                status=status.value,
                result=result,
                events=events,
                partial_reason=partial_reason,
                error_code=error.code if error else None,
                error_message=error.message if error else None,
                finished_at=datetime.now(UTC),
                lease_owner=None,
                lease_expires_at=None,
            )
        )

    async def update_input(self, run_id: UUID, input: dict[str, Any]) -> None:
        await self._s.execute(update(AgentRunRow).where(AgentRunRow.id == run_id).values(input=input))

    async def fail_unfinished_chat_runs(self, reason: RunError) -> list[UUID]:
        rows = await self._s.scalars(
            update(AgentRunRow)
            .where(
                AgentRunRow.operation.in_([op.value for op in CHAT_OPERATIONS]),
                AgentRunRow.status.in_([RunStatus.QUEUED.value, RunStatus.RUNNING.value]),
            )
            .values(
                status=RunStatus.FAILED.value,
                error_code=reason.code,
                error_message=reason.message,
                finished_at=datetime.now(UTC),
            )
            .returning(AgentRunRow.id)
        )
        return list(rows)

    async def list_for_session(self, session_id: UUID) -> Sequence[AgentRun]:
        rows = await self._s.scalars(
            select(AgentRunRow).where(AgentRunRow.session_id == session_id).order_by(AgentRunRow.created_at)
        )
        return [run_from_row(r) for r in rows]


def _message_from_row(row: ChatMessageRow) -> ChatMessage:
    return ChatMessage(
        id=row.id,
        session_id=row.session_id,
        role=ChatRole(row.role),
        text=row.text,
        created_at=row.created_at,
        run_id=row.run_id,
        run_status=row.run_status,
        steps=row.steps or [],
        evidence=row.evidence or [],
        draft=row.draft,
    )


class SqlChatRepository(ChatRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add_session(self, session: ChatSession) -> None:
        self._s.add(
            ChatSessionRow(
                id=session.id,
                kind=session.kind.value,
                teacher_id=session.teacher_id,
                discipline_id=session.discipline_id,
                assignment_version_ref=session.assignment_version_ref,
                attempt_id=session.attempt_id,
                review_run_id=session.review_run_id,
                created_at=session.created_at,
            )
        )

    async def get_session(self, session_id: UUID) -> ChatSession | None:
        row = await self._s.get(ChatSessionRow, session_id)
        if row is None:
            return None
        return ChatSession(
            id=row.id,
            kind=ChatKind(row.kind),
            created_at=row.created_at,
            teacher_id=row.teacher_id,
            discipline_id=row.discipline_id,
            assignment_version_ref=row.assignment_version_ref,
            attempt_id=row.attempt_id,
            review_run_id=row.review_run_id,
        )

    async def add_message(self, message: ChatMessage) -> None:
        self._s.add(
            ChatMessageRow(
                id=message.id,
                session_id=message.session_id,
                role=message.role.value,
                text=message.text,
                run_id=message.run_id,
                run_status=message.run_status,
                steps=message.steps,
                evidence=message.evidence,
                draft=message.draft,
                created_at=message.created_at,
            )
        )

    async def list_messages(self, session_id: UUID) -> Sequence[ChatMessage]:
        rows = await self._s.scalars(
            select(ChatMessageRow)
            .where(ChatMessageRow.session_id == session_id)
            .order_by(ChatMessageRow.created_at, ChatMessageRow.role.desc())
        )
        return [_message_from_row(r) for r in rows]

    async def get_message_by_run(self, run_id: UUID) -> ChatMessage | None:
        row = await self._s.scalar(
            select(ChatMessageRow).where(
                ChatMessageRow.run_id == run_id, ChatMessageRow.role == ChatRole.ASSISTANT.value
            )
        )
        return _message_from_row(row) if row else None


class SqlToolCallRepository(ToolCallRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, call: ToolCall) -> None:
        self._s.add(
            ToolCallRow(
                id=call.id,
                run_id=call.run_id,
                scope=call.scope,
                tool=call.tool,
                effect=call.effect.value,
                args=call.args,
                status=call.status.value,
                started_at=call.started_at,
            )
        )

    async def finish(
        self,
        call_id: UUID,
        *,
        status: ToolCallStatus,
        result: dict[str, Any] | None,
        error: str | None,
        finished_at: datetime,
        duration_ms: int,
    ) -> None:
        await self._s.execute(
            update(ToolCallRow)
            .where(ToolCallRow.id == call_id)
            .values(
                status=status.value,
                result=result,
                error=error,
                finished_at=finished_at,
                duration_ms=duration_ms,
            )
        )

    async def list_for_run(self, run_id: UUID) -> Sequence[ToolCall]:
        rows = await self._s.scalars(
            select(ToolCallRow).where(ToolCallRow.run_id == run_id).order_by(ToolCallRow.started_at)
        )
        return [
            ToolCall(
                id=r.id,
                run_id=r.run_id,
                scope=r.scope,
                tool=r.tool,
                effect=ToolEffect(r.effect),
                args=r.args,
                status=ToolCallStatus(r.status),
                started_at=r.started_at,
                finished_at=r.finished_at,
                duration_ms=r.duration_ms,
                result=r.result,
                error=r.error,
            )
            for r in rows
        ]

    async def set_status(self, call_id: UUID, status: ToolCallStatus, error: str) -> None:
        await self._s.execute(
            update(ToolCallRow).where(ToolCallRow.id == call_id).values(status=status.value, error=error)
        )


class SqlEvidenceRepository(EvidenceRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, evidence: Evidence) -> None:
        self._s.add(
            EvidenceRow(
                id=evidence.id,
                run_id=evidence.run_id,
                tool_call_id=evidence.tool_call_id,
                scope=evidence.scope,
                kind=evidence.kind.value,
                ref=evidence.ref,
                excerpt=evidence.excerpt,
            )
        )

    async def list_for_runs(self, run_ids: Sequence[UUID]) -> Sequence[Evidence]:
        if not run_ids:
            return []
        rows = await self._s.scalars(
            select(EvidenceRow).where(EvidenceRow.run_id.in_(list(run_ids))).order_by(EvidenceRow.created_at)
        )
        return [
            Evidence(
                id=r.id,
                run_id=r.run_id,
                kind=EvidenceKind(r.kind),
                ref=r.ref,
                excerpt=r.excerpt,
                scope=r.scope,
                tool_call_id=r.tool_call_id,
            )
            for r in rows
        ]


def _rule_from_row(row: TeacherMemoryRuleRow) -> MemoryRule:
    return MemoryRule(
        id=row.id,
        teacher_id=row.teacher_id,
        discipline_id=row.discipline_id,
        text=row.text,
        version=row.version,
        is_active=row.is_active,
        created_at=row.created_at,
        updated_at=row.updated_at,
        source_ref=row.source_ref,
        source=row.source or {},
        indexed_version=row.indexed_version,
    )


class SqlMemoryRuleRepository(MemoryRuleRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def add(self, rule: MemoryRule) -> None:
        self._s.add(
            TeacherMemoryRuleRow(
                id=rule.id,
                teacher_id=rule.teacher_id,
                discipline_id=rule.discipline_id,
                text=rule.text,
                source_ref=rule.source_ref,
                source=rule.source,
                version=rule.version,
                is_active=rule.is_active,
                indexed_version=rule.indexed_version,
                created_at=rule.created_at,
                updated_at=rule.updated_at,
            )
        )

    async def get(self, rule_id: UUID) -> MemoryRule | None:
        row = await self._s.get(TeacherMemoryRuleRow, rule_id)
        return _rule_from_row(row) if row else None

    async def get_by_source_ref(self, teacher_id: str, discipline_id: str, source_ref: str) -> MemoryRule | None:
        row = await self._s.scalar(
            select(TeacherMemoryRuleRow).where(
                TeacherMemoryRuleRow.teacher_id == teacher_id,
                TeacherMemoryRuleRow.discipline_id == discipline_id,
                TeacherMemoryRuleRow.source_ref == source_ref,
            )
        )
        return _rule_from_row(row) if row else None

    async def list(
        self, teacher_id: str, discipline_id: str, *, include_inactive: bool = False, limit: int = 200
    ) -> Sequence[MemoryRule]:
        query = select(TeacherMemoryRuleRow).where(
            TeacherMemoryRuleRow.teacher_id == teacher_id,
            TeacherMemoryRuleRow.discipline_id == discipline_id,
        )
        if not include_inactive:
            query = query.where(TeacherMemoryRuleRow.is_active.is_(True))
        rows = await self._s.scalars(query.order_by(TeacherMemoryRuleRow.created_at).limit(limit))
        return [_rule_from_row(r) for r in rows]

    async def get_many(self, rule_ids: Sequence[UUID]) -> Sequence[MemoryRule]:
        if not rule_ids:
            return []
        rows = await self._s.scalars(select(TeacherMemoryRuleRow).where(TeacherMemoryRuleRow.id.in_(list(rule_ids))))
        return [_rule_from_row(r) for r in rows]

    async def update(self, rule: MemoryRule) -> None:
        await self._s.execute(
            update(TeacherMemoryRuleRow)
            .where(TeacherMemoryRuleRow.id == rule.id)
            .values(
                text=rule.text,
                is_active=rule.is_active,
                version=rule.version,
                updated_at=rule.updated_at,
            )
        )

    async def delete(self, rule_id: UUID) -> None:
        await self._s.execute(delete(TeacherMemoryRuleRow).where(TeacherMemoryRuleRow.id == rule_id))

    async def set_indexed_version(self, rule_id: UUID, version: int) -> None:
        await self._s.execute(
            update(TeacherMemoryRuleRow)
            .where(TeacherMemoryRuleRow.id == rule_id, TeacherMemoryRuleRow.version == version)
            .values(indexed_version=version)
        )

    async def list_needing_index(self, limit: int = 100) -> Sequence[MemoryRule]:
        rows = await self._s.scalars(
            select(TeacherMemoryRuleRow)
            .where(
                TeacherMemoryRuleRow.is_active.is_(True),
                (TeacherMemoryRuleRow.indexed_version.is_(None))
                | (TeacherMemoryRuleRow.indexed_version != TeacherMemoryRuleRow.version),
            )
            .limit(limit)
        )
        return [_rule_from_row(r) for r in rows]

    async def list_all_active(self) -> Sequence[MemoryRule]:
        rows = await self._s.scalars(select(TeacherMemoryRuleRow).where(TeacherMemoryRuleRow.is_active.is_(True)))
        return [_rule_from_row(r) for r in rows]


class SqlDocumentCacheRepository(DocumentCacheRepository):
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def get(self, sha256: str) -> ParsedDocument | None:
        row = await self._s.get(DocumentCacheRow, sha256)
        if row is None:
            return None
        return ParsedDocument(
            sha256=row.sha256,
            content_type=row.content_type,
            pages=list(row.pages.get("pages", [])),
            outline=[OutlineSection(**s) for s in row.outline],
            line_based=row.line_based,
            page_line_starts=list(row.pages.get("line_starts", [])),
        )

    async def put(self, document: ParsedDocument) -> None:
        await self._s.merge(
            DocumentCacheRow(
                sha256=document.sha256,
                content_type=document.content_type,
                pages={"pages": document.pages, "line_starts": document.page_line_starts},
                outline=[s.to_dict() for s in document.outline],
                line_based=document.line_based,
            )
        )
