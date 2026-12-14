"""Agent chat sessions: the backend keeps a link, the agent service keeps the history (section 8)."""

import structlog

from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.domain.common.errors import NotFoundError
from skillproof.domain.reviews.entities import AgentChat, ChatKind

logger = structlog.get_logger()


async def open_session(uow: UnitOfWork, agents: AgentClient, chat: AgentChat) -> str:
    """Create a session in the agent service and store the link on ``chat`` (the caller commits).

    Used for a new chat and to replace a link the agent service does not know: chats built by the
    fake client for demo data, or an agents database that was reset.
    """
    previous = chat.agent_session_id
    if chat.kind is ChatKind.ASSIGNMENT_DRAFT:
        version = await uow.versions.get(chat.assignment_version_id) if chat.assignment_version_id else None
        assignment = await uow.assignments.get(version.assignment_id) if version else None
        if version is None or assignment is None:
            raise NotFoundError("assignment.draft.not_found", "Черновик не найден")
        session_id = await agents.create_assignment_chat(assignment.teacher_id, assignment.discipline_id, version.id)
    else:
        if chat.attempt_id is None:
            raise NotFoundError("submission.attempt.not_found", "Попытка не найдена")
        review = await uow.review_runs.latest_for_attempt(chat.attempt_id)
        session_id = await agents.create_submission_chat(chat.attempt_id, review.agent_run_id if review else None)
    chat.agent_session_id = session_id
    if previous is not None:
        logger.warning("agent_session_recreated", chat_id=str(chat.id), chat_kind=chat.kind.value)
    return session_id
