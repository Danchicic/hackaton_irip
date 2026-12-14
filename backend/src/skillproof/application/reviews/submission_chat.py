import uuid

from skillproof.application.agents.sessions import open_session
from skillproof.application.dto.chat import ChatAcceptedDTO, ChatHistoryDTO
from skillproof.application.interfaces.agents import AgentClient, AgentSessionNotFoundError
from skillproof.application.interfaces.tasks import PROCESS_AGENT_REQUEST, TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.submissions.common import load_teacher_submission
from skillproof.domain.common.errors import ConflictError
from skillproof.domain.reviews.entities import AgentChat, AgentRequest, AgentRequestKind, ChatKind
from skillproof.domain.submissions.entities import SubmissionAttempt


class SubmissionChatService:
    """Chat with AssistantAgent about the current attempt (screen 7). A new attempt — a new chat."""

    def __init__(self, uow: UnitOfWork, agents: AgentClient, tasks: TaskQueue) -> None:
        self._uow = uow
        self._agents = agents
        self._tasks = tasks

    async def history(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> ChatHistoryDTO:
        _, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        chat = await self._ensure_chat(attempt)
        assert chat.agent_session_id is not None
        try:
            items = await self._agents.submission_chat_messages(chat.agent_session_id)
        except AgentSessionNotFoundError:
            await open_session(self._uow, self._agents, chat)
            await self._uow.commit()
            items = []
        return ChatHistoryDTO(chat_id=chat.id, items=items)

    async def send_message(
        self, teacher_id: uuid.UUID, submission_id: uuid.UUID, text: str, client_message_id: uuid.UUID
    ) -> ChatAcceptedDTO:
        key = f"chat:{client_message_id}"
        existing = await self._uow.agent_requests.get_by_idempotency_key(key)
        if existing is not None:
            if existing.requested_by != teacher_id or existing.chat_id is None:
                raise ConflictError("chat.client_message_id.reused", "Этот client_message_id уже использован")
            return ChatAcceptedDTO(chat_id=existing.chat_id, client_message_id=client_message_id)
        _, _, attempt = await load_teacher_submission(self._uow, teacher_id, submission_id)
        chat = await self._ensure_chat(attempt)
        request = AgentRequest(
            kind=AgentRequestKind.SUBMISSION_CHAT,
            idempotency_key=key,
            requested_by=teacher_id,
            chat_id=chat.id,
            attempt_id=attempt.id,
            client_message_id=client_message_id,
            payload={"text": text},
        )
        self._uow.agent_requests.add(request)
        await self._uow.commit()
        await self._tasks.enqueue(PROCESS_AGENT_REQUEST, request_id=str(request.id))
        return ChatAcceptedDTO(chat_id=chat.id, client_message_id=client_message_id)

    async def _ensure_chat(self, attempt: SubmissionAttempt) -> AgentChat:
        chat = await self._uow.agent_chats.get_for_attempt(attempt.id)
        if chat is None:
            chat = AgentChat(kind=ChatKind.SUBMISSION, attempt_id=attempt.id)
            self._uow.agent_chats.add(chat)
        if chat.agent_session_id is None:
            await open_session(self._uow, self._agents, chat)
            await self._uow.commit()
        return chat
