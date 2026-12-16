"""Teacher profile on PostgreSQL: AsyncPostgresStore, advisory lock and the stored chat (cases M3 and M6).

docs/specs/irip-final/01-product.md, "Решения по реализации памяти". The model is the deterministic fake.
"""

import asyncio
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from dishka import AsyncContainer
from langchain_core.language_models import BaseChatModel
from langgraph.store.base import BaseStore

from skillproof_agents.application.dto import ProfileUpdateRequest
from skillproof_agents.application.graphs.profile.graph import Turn
from skillproof_agents.application.graphs.profile.store import ProfileStore
from skillproof_agents.application.interfaces.clock import Clock
from skillproof_agents.application.interfaces.llm import ChatModelFactory, StructuredMethod
from skillproof_agents.application.interfaces.locks import ProfileLock
from skillproof_agents.application.interfaces.uow import UnitOfWorkFactory
from skillproof_agents.application.profile.service import ProfileService
from skillproof_agents.application.runs.errors import AgentRunError
from skillproof_agents.application.runs.service import RunService
from skillproof_agents.domain.profile import PreferenceState
from tests.integration.conftest import parse_sse
from tests.unit.test_profile_memory_cases import ScriptedModel


class Models(ChatModelFactory):
    def __init__(self, model: BaseChatModel) -> None:
        self._model = model

    @property
    def model_name(self) -> str:
        return "scripted"

    @property
    def structured_method(self) -> StructuredMethod:
        return "function_calling"

    def create(self) -> BaseChatModel:
        return self._model

    async def health(self) -> bool:
        return True


async def _service(container: AsyncContainer, model: BaseChatModel | None = None) -> ProfileService:
    return ProfileService(
        uow=await container.get(UnitOfWorkFactory),
        runs=await container.get(RunService),
        store=await container.get(BaseStore),
        lock=await container.get(ProfileLock),
        models=Models(model or ScriptedModel()),
        clock=await container.get(Clock),
        token_budget=1_000_000,
    )


async def _chat(client: httpx.AsyncClient, teacher: str, discipline: str, turns: list[tuple[str, bool]]) -> list[str]:
    """Writes a chat through the API; returns the session id and the teacher message ids in order."""
    session = (
        await client.post(
            "/assignment-chats",
            json={"teacher_id": teacher, "discipline_id": discipline, "assignment_version_ref": str(uuid4())},
        )
    ).json()["session_id"]
    for index, (text, use_memory) in enumerate(turns):
        body = {
            "text": text,
            "draft": {"requirements": [], "questions": []},
            "submission_format": "github",
            "use_methodology": False,
            "use_memory": use_memory,
        }
        response = await client.post(
            f"/assignment-chats/{session}/messages", json=body, headers={"Idempotency-Key": f"{session}:{index}"}
        )
        assert parse_sse(response.text)[-1][0] == "run_finished"
    history = (await client.get(f"/assignment-chats/{session}/messages")).json()["items"]
    return [session, *[m["id"] for m in history if m["role"] == "teacher"]]


def _request(
    teacher: str, discipline: str, assignment: str, session: str, requirements: list[dict[str, Any]]
) -> ProfileUpdateRequest:
    return ProfileUpdateRequest.model_validate(
        {
            "teacher_id": teacher,
            "discipline_id": discipline,
            "assignment_id": assignment,
            "version_id": f"{assignment}-v1",
            "version_number": 1,
            "session_id": session,
            "requirements": requirements,
        }
    )


QUESTION = "А если в базе всё-таки появится второй пользователь? Сравни список до и после повтора"
POINT = "После отклонённого повтора список пользователей остался прежним"


async def test_m6_turns_with_memory_off_are_only_markers_and_give_no_preference(
    client: httpx.AsyncClient, container: AsyncContainer
) -> None:
    teacher, discipline = f"mt-off-{uuid4().hex[:6]}", "md-1"
    session, first, skipped, last = await _chat(
        client,
        teacher,
        discipline,
        [("Сформируй требования по методичке", True), (QUESTION, False), ("Что ещё стоит добавить?", True)],
    )
    service = await _service(container)
    request = _request(
        teacher,
        discipline,
        "a-off",
        session,
        [{"id": "r-1", "text": POINT, "sources": [{"kind": "chat", "ref": f"message:{skipped}"}]}],
    )
    turns = await service.load_turns(request)
    assert [(t["message_id"], t["role"]) for t in turns if t["role"] != "assistant"] == [
        (first, "teacher"),
        (skipped, "skipped"),
        (last, "teacher"),
    ]
    assert "text" not in next(t for t in turns if t["role"] == "skipped")
    assert all(QUESTION not in str(t.get("text", "")) for t in turns)
    assert sum(t["role"] == "assistant" for t in turns) == 2  # The answer to the skipped reply is dropped too.

    run = await service.start_update(f"profile:{uuid4()}", request)
    result = await service.process(run)
    assert result["preferences"] == []
    assert await ProfileStore(await container.get(BaseStore)).general(teacher) == []


@pytest.mark.parametrize(
    ("model", "code"),
    [
        (ScriptedModel(failure=ConnectionError("provider is down")), "profile.unavailable"),
        (ScriptedModel(script=lambda ctx: {"observations": [{"statement": 1}]}), "profile.invalid_output"),
    ],
    ids=["unavailable", "invalid-output"],
)
async def test_m6_failed_update_keeps_the_profile_and_retry_after_recovery_is_safe(
    client: httpx.AsyncClient, container: AsyncContainer, model: BaseChatModel, code: str
) -> None:
    teacher, discipline = f"mt-fail-{uuid4().hex[:6]}", "md-1"
    session, question = await _chat(client, teacher, discipline, [(QUESTION, True)])
    request = _request(
        teacher,
        discipline,
        "a-fail",
        session,
        [{"id": "r-1", "text": POINT, "sources": [{"kind": "chat", "ref": f"message:{question}"}]}],
    )
    profile = ProfileStore(await container.get(BaseStore))
    broken = await _service(container, model)
    run = await broken.start_update(f"profile:{uuid4()}", request)
    with pytest.raises(AgentRunError) as failed:
        await broken.process(run)
    assert failed.value.code == code
    assert await profile.general(teacher) == []
    assert await profile.assignment_record(teacher, "a-fail") is None

    recovered = await _service(container)
    for _ in range(2):  # A retry after recovery and a redelivery of the same publication.
        await recovered.process(await recovered.start_update(f"profile:{uuid4()}", request))
    (preference,) = await profile.general(teacher)
    assert [c.assignment_id for c in preference.confirmations] == ["a-fail"]
    assert preference.state is PreferenceState.OBSERVED


class BarrierService(ProfileService):
    """Both publications load their chats before either reads the profile and writes."""

    def __init__(self, inner: ProfileService, barrier: asyncio.Barrier) -> None:
        self.__dict__.update(inner.__dict__)
        self._barrier = barrier
        self._waited: set[UUID] = set()

    async def load_turns(self, request: ProfileUpdateRequest) -> list[Turn]:
        turns = await super().load_turns(request)
        if request.session_id is not None and request.session_id not in self._waited:
            self._waited.add(request.session_id)
            await self._barrier.wait()
        return turns


async def test_m3_parallel_publications_on_postgres_give_one_preference_with_two_bases(
    client: httpx.AsyncClient, container: AsyncContainer
) -> None:
    teacher = f"mt-par-{uuid4().hex[:6]}"
    session_a, question_a = await _chat(client, teacher, "md-1", [(QUESTION, True)])
    booking = "Место уже забронировано на первого клиента. Как убедимся, что после отказа бронь осталась за ним?"
    session_b, question_b = await _chat(client, teacher, "md-2", [(booking, True)])
    service = BarrierService(await _service(container), asyncio.Barrier(2))
    requests = [
        _request(
            teacher,
            "md-1",
            "a-registration",
            session_a,
            [{"id": "r-a", "text": POINT, "sources": [{"kind": "chat", "ref": f"message:{question_a}"}]}],
        ),
        _request(
            teacher,
            "md-2",
            "a-booking",
            session_b,
            [
                {
                    "id": "r-b",
                    "text": "После отказа во второй брони владелец места остался прежним",
                    "sources": [{"kind": "chat", "ref": f"message:{question_b}"}],
                }
            ],
        ),
    ]
    runs = [await service.start_update(f"profile:{uuid4()}", r) for r in requests]
    await asyncio.gather(*(service.process(run) for run in runs))
    (preference,) = await ProfileStore(await container.get(BaseStore)).general(teacher)
    assert {c.assignment_id for c in preference.confirmations} == {"a-registration", "a-booking"}
    assert preference.state is PreferenceState.ACTIVE
