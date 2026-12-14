"""Assignment and submission chats (AssignmentAgent, AssistantAgent). Message replies are SSE."""

from collections.abc import AsyncIterator
from typing import Annotated, Any
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Depends, Request, status
from fastapi.sse import EventSourceResponse, ServerSentEvent

from skillproof_agents.application.chats.service import ChatService
from skillproof_agents.application.dto import (
    AssignmentMessageRequest,
    AssignmentQuestionsRequest,
    CreateAssignmentChat,
    CreateSubmissionChat,
    SubmissionMessageRequest,
)
from skillproof_agents.domain.chat import ChatKind
from skillproof_agents.domain.runs import AgentRun
from skillproof_agents.presentation.api.deps import IdempotencyKey, ServiceAuth, resolve
from skillproof_agents.presentation.api.sse import run_events

assignment_router = APIRouter(
    prefix="/assignment-chats", tags=["assignment-chats"], dependencies=[ServiceAuth], route_class=DishkaRoute
)
submission_router = APIRouter(
    prefix="/submission-chats", tags=["submission-chats"], dependencies=[ServiceAuth], route_class=DishkaRoute
)
# SSE endpoints resolve services through dependencies, outside of the DishkaRoute wrapper.
assignment_stream_router = APIRouter(prefix="/assignment-chats", tags=["assignment-chats"], dependencies=[ServiceAuth])
submission_stream_router = APIRouter(prefix="/submission-chats", tags=["submission-chats"], dependencies=[ServiceAuth])


@assignment_router.post("", status_code=status.HTTP_201_CREATED)
async def create_assignment_chat(body: CreateAssignmentChat, chats: FromDishka[ChatService]) -> dict[str, Any]:
    session = await chats.create_assignment_session(body)
    return {"session_id": str(session.id), "created_at": session.created_at.isoformat()}


@assignment_router.get("/{session_id}/messages")
async def assignment_history(session_id: UUID, chats: FromDishka[ChatService]) -> dict[str, Any]:
    return {"session_id": str(session_id), "items": await chats.history(session_id, ChatKind.ASSIGNMENT)}


@submission_router.post("", status_code=status.HTTP_201_CREATED)
async def create_submission_chat(body: CreateSubmissionChat, chats: FromDishka[ChatService]) -> dict[str, Any]:
    session = await chats.create_submission_session(body)
    return {"session_id": str(session.id), "created_at": session.created_at.isoformat()}


@submission_router.get("/{session_id}/messages")
async def submission_history(session_id: UUID, chats: FromDishka[ChatService]) -> dict[str, Any]:
    return {"session_id": str(session_id), "items": await chats.history(session_id, ChatKind.SUBMISSION)}


async def _start_assignment_message(
    request: Request, session_id: UUID, body: AssignmentMessageRequest, key: IdempotencyKey
) -> tuple[ChatService, AgentRun]:
    chats = await resolve(request, ChatService)
    return chats, await chats.start(session_id, ChatKind.ASSIGNMENT, key, body)


async def _start_assignment_questions(
    request: Request, session_id: UUID, body: AssignmentQuestionsRequest, key: IdempotencyKey
) -> tuple[ChatService, AgentRun]:
    chats = await resolve(request, ChatService)
    return chats, await chats.start(session_id, ChatKind.ASSIGNMENT, key, body)


async def _start_submission_message(
    request: Request, session_id: UUID, body: SubmissionMessageRequest, key: IdempotencyKey
) -> tuple[ChatService, AgentRun]:
    chats = await resolve(request, ChatService)
    return chats, await chats.start(session_id, ChatKind.SUBMISSION, key, body)


Started = tuple[ChatService, AgentRun]


@assignment_stream_router.post("/{session_id}/messages", response_class=EventSourceResponse)
async def post_assignment_message(
    started: Annotated[Started, Depends(_start_assignment_message)],
) -> AsyncIterator[ServerSentEvent]:
    async for event in run_events(*started):
        yield event


@assignment_stream_router.post("/{session_id}/questions/generate", response_class=EventSourceResponse)
async def generate_assignment_questions(
    started: Annotated[Started, Depends(_start_assignment_questions)],
) -> AsyncIterator[ServerSentEvent]:
    async for event in run_events(*started):
        yield event


@submission_stream_router.post("/{session_id}/messages", response_class=EventSourceResponse)
async def post_submission_message(
    started: Annotated[Started, Depends(_start_submission_message)],
) -> AsyncIterator[ServerSentEvent]:
    async for event in run_events(*started):
        yield event
