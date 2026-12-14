import json
from collections.abc import AsyncIterator

from fastapi.sse import ServerSentEvent

from skillproof_agents.application.chats.service import ChatService
from skillproof_agents.domain.runs import AgentRun


async def run_events(chats: ChatService, run: AgentRun) -> AsyncIterator[ServerSentEvent]:
    async for event in chats.events(run):
        # raw_data keeps Cyrillic readable; the payload is still a single-line JSON object.
        yield ServerSentEvent(
            event=event["event"], raw_data=json.dumps(event["data"], ensure_ascii=False), id=event["id"]
        )
