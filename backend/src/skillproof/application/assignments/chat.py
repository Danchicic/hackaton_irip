import uuid

from skillproof.application.agents.sessions import open_session
from skillproof.application.assignments.common import load_draft
from skillproof.application.dto.chat import ChatAcceptedDTO, ChatHistoryDTO
from skillproof.application.interfaces.agents import AgentClient, AgentSessionNotFoundError
from skillproof.application.interfaces.tasks import PROCESS_AGENT_REQUEST, TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.domain.assignments.entities import AssignmentVersion, QuestionKind
from skillproof.domain.common.errors import ConflictError
from skillproof.domain.reviews.entities import AgentChat, AgentRequest, AgentRequestKind, ChatKind


class AssignmentChatService:
    """Chat with AssignmentAgent and «Сгенерировать ещё» in the wizard (section 5.3)."""

    def __init__(self, uow: UnitOfWork, agents: AgentClient, tasks: TaskQueue) -> None:
        self._uow = uow
        self._agents = agents
        self._tasks = tasks

    async def history(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> ChatHistoryDTO:
        _, version = await load_draft(self._uow, teacher_id, assignment_id)
        chat = await self._ensure_chat(version)
        assert chat.agent_session_id is not None
        try:
            items = await self._agents.assignment_chat_messages(chat.agent_session_id)
        except AgentSessionNotFoundError:
            await open_session(self._uow, self._agents, chat)
            await self._uow.commit()
            items = []
        return ChatHistoryDTO(chat_id=chat.id, items=items)

    async def send_message(
        self,
        teacher_id: uuid.UUID,
        assignment_id: uuid.UUID,
        text: str,
        use_methodology: bool,
        use_memory: bool,
        client_message_id: uuid.UUID,
    ) -> ChatAcceptedDTO:
        payload = {"text": text, "use_methodology": use_methodology, "use_memory": use_memory}
        return await self._request(
            teacher_id, assignment_id, AgentRequestKind.ASSIGNMENT_CHAT, payload, client_message_id
        )

    async def generate_questions(
        self,
        teacher_id: uuid.UUID,
        assignment_id: uuid.UUID,
        kind: QuestionKind,
        count: int,
        client_message_id: uuid.UUID,
    ) -> ChatAcceptedDTO:
        payload: dict[str, object] = {"kind": kind.value, "count": count}
        return await self._request(
            teacher_id, assignment_id, AgentRequestKind.ASSIGNMENT_QUESTIONS, payload, client_message_id
        )

    async def _request(
        self,
        teacher_id: uuid.UUID,
        assignment_id: uuid.UUID,
        kind: AgentRequestKind,
        payload: dict[str, object],
        client_message_id: uuid.UUID,
    ) -> ChatAcceptedDTO:
        key = f"chat:{client_message_id}"
        existing = await self._uow.agent_requests.get_by_idempotency_key(key)
        if existing is not None:
            if existing.requested_by != teacher_id or existing.chat_id is None:
                raise ConflictError("chat.client_message_id.reused", "Этот client_message_id уже использован")
            return ChatAcceptedDTO(chat_id=existing.chat_id, client_message_id=client_message_id)
        _, version = await load_draft(self._uow, teacher_id, assignment_id)
        chat = await self._ensure_chat(version)
        request = AgentRequest(
            kind=kind,
            idempotency_key=key,
            requested_by=teacher_id,
            chat_id=chat.id,
            client_message_id=client_message_id,
            payload=payload,
        )
        self._uow.agent_requests.add(request)
        await self._uow.commit()
        await self._tasks.enqueue(PROCESS_AGENT_REQUEST, request_id=str(request.id))
        return ChatAcceptedDTO(chat_id=chat.id, client_message_id=client_message_id)

    async def _ensure_chat(self, version: AssignmentVersion) -> AgentChat:
        chat = await self._uow.agent_chats.get_for_version(version.id)
        if chat is None:
            chat = AgentChat(kind=ChatKind.ASSIGNMENT_DRAFT, assignment_version_id=version.id)
            self._uow.agent_chats.add(chat)
        if chat.agent_session_id is None:
            await open_session(self._uow, self._agents, chat)
            await self._uow.commit()
        return chat
