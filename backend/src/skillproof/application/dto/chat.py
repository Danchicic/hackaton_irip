import uuid
from dataclasses import dataclass

from skillproof.application.dto.agents import AgentChatMessage


@dataclass(frozen=True, slots=True)
class ChatHistoryDTO:
    chat_id: uuid.UUID
    items: list[AgentChatMessage]


@dataclass(frozen=True, slots=True)
class ChatAcceptedDTO:
    chat_id: uuid.UUID
    client_message_id: uuid.UUID
