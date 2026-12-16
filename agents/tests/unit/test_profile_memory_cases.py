"""Teacher profile memory, cases M1–M6 of docs/specs/irip-final/01-product.md ("Решения по реализации памяти").

Every case first reproduced a gap on the graph with the deterministic model; the tests keep the fixed behaviour.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from pydantic import ConfigDict, Field

from skillproof_agents.application.dto import ProfileUpdateRequest, PublishedRequirement
from skillproof_agents.application.graphs.assignment.graph import AssignmentDeps, build_assignment_graph
from skillproof_agents.application.graphs.common.llm import StructuredOutputError, TokenUsage
from skillproof_agents.application.graphs.profile.graph import (
    ObservationOut,
    ProfileDeps,
    build_profile_graph,
    verify_observations,
)
from skillproof_agents.application.graphs.profile.store import ProfileStore
from skillproof_agents.application.prompts import load_prompt
from skillproof_agents.domain.profile import Preference, PreferenceScope, PreferenceState
from skillproof_agents.infrastructure.db.locks import InProcessProfileLock
from skillproof_agents.infrastructure.llm.fake.common import extract_context
from skillproof_agents.infrastructure.llm.fake.model import FakeChatModel
from skillproof_agents.infrastructure.llm.fake.profile import STATEMENT
from tests.fakes.graphs import base_deps, config

TEACHER = "t-1"
API, DB = "d-api", "d-db"
NOW = datetime(2026, 12, 16, tzinfo=UTC)

REGISTRATION: list[dict[str, Any]] = [
    {"message_id": "m-a1", "role": "teacher", "text": "Сформируй требования по методичке"},
    {"message_id": "m-a2", "role": "assistant", "text": "Предлагаю проверить 409 при повторе"},
    {
        "message_id": "m-a3",
        "role": "teacher",
        "text": "А если в базе всё-таки появится второй пользователь? Сравни список до и после повтора",
    },
]
REGISTRATION_REQS: list[dict[str, Any]] = [
    {"id": "r-a1", "text": "Повторная регистрация отклоняется с 409", "check_hint": None, "sources": []},
    {
        "id": "r-a2",
        "text": "После отклонённого повтора список пользователей остался прежним",
        "check_hint": "Сравнить список до и после",
        "sources": [{"kind": "chat", "ref": "message:m-a3"}],
    },
]
BOOKING: list[dict[str, Any]] = [
    {"message_id": "m-b1", "role": "teacher", "text": "Требования по методичке"},
    {
        "message_id": "m-b2",
        "role": "teacher",
        "text": "Место уже забронировано на первого клиента. Как убедимся, что после отказа бронь осталась за ним?",
    },
]
BOOKING_METHODOLOGY = {
    "id": "r-b0",
    "text": "Вторая бронь на занятое место отклоняется с 409",
    "check_hint": "HTTP-запрос к приложению: ожидается статус 409",
    "sources": [{"kind": "methodology", "ref": "s2"}],
}
BOOKING_POINT = {
    "id": "r-b1",
    "text": "После отказа во второй брони владелец места остался прежним",
    "check_hint": None,
    "sources": [{"kind": "chat", "ref": "message:m-b2"}],
}

Script = Callable[[dict[str, Any]], dict[str, Any]]


class ScriptedModel(FakeChatModel):
    """The fake model with an optional scripted extraction and an optional gate before every answer."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    script: Script | None = None
    gate: asyncio.Event | None = None
    entered: asyncio.Event | None = None
    failure: Exception | None = None
    contexts: list[dict[str, Any]] = Field(default_factory=list)

    def _decide(self, messages: list[BaseMessage], kwargs: dict[str, Any]) -> AIMessage:
        if self.failure is not None:
            raise self.failure
        ctx = extract_context(messages)
        self.contexts.append(ctx)
        tools = [t["function"]["name"] for t in kwargs.get("tools") or []]
        if self.script is not None and tools == ["ObservationsOut"]:
            args = self.script(ctx)
            return AIMessage(
                content="", tool_calls=[{"name": "ObservationsOut", "args": args, "id": "s", "type": "tool_call"}]
            )
        return super()._decide(messages, kwargs)

    async def _agenerate(self, messages: list[BaseMessage], stop: list[str] | None = None, **kwargs: Any) -> Any:
        if self.entered is not None:
            self.entered.set()
        if self.gate is not None:
            await self.gate.wait()
        return self._generate(messages, stop, **kwargs)


class Profile:
    def __init__(self) -> None:
        self.store = InMemoryStore()
        self.lock = InProcessProfileLock()
        self.turns: dict[str, list[dict[str, Any]]] = {}

    async def update(
        self,
        assignment: str,
        *,
        turns: list[dict[str, Any]],
        requirements: list[dict[str, Any]],
        discipline: str = API,
        version: int = 1,
        model: Any = None,
        before_load: Callable[[], Awaitable[None]] | None = None,
    ) -> dict[str, Any]:
        self.turns[f"{assignment}@{version}"] = turns

        async def load_turns(request: ProfileUpdateRequest) -> list[dict[str, Any]]:
            if before_load is not None:
                await before_load()
            return self.turns[f"{request.assignment_id}@{request.version_number}"]

        deps = ProfileDeps(
            model=model or FakeChatModel(),
            structured_method="function_calling",
            prompt=load_prompt("profile"),
            usage=TokenUsage(1_000_000),
            load_turns=load_turns,
            lock=self.lock,
            now=lambda: NOW,
            run_id=uuid4(),
        )
        request = ProfileUpdateRequest(
            teacher_id=TEACHER,
            discipline_id=discipline,
            assignment_id=assignment,
            version_id=f"{assignment}-v{version}",
            version_number=version,
            session_id=uuid4(),
            requirements=[PublishedRequirement.model_validate(r) for r in requirements],
        )
        state = await build_profile_graph(deps, self.store).ainvoke({"request": request.model_dump(mode="json")})
        return dict(state["result"])

    @property
    def view(self) -> ProfileStore:
        return ProfileStore(self.store)

    async def activate(self) -> Preference:
        await self.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS)
        await self.update("a-booking", turns=BOOKING, requirements=[BOOKING_METHODOLOGY, BOOKING_POINT])
        (preference,) = await self.view.applicable(TEACHER, API)
        return preference

    def dump(self) -> list[tuple[tuple[str, ...], str, Any]]:
        items = self.store.search(("teacher_profile",), limit=1000)
        return sorted((tuple(i.namespace), i.key, i.value) for i in items)


def _new_ids(requirements: list[dict[str, Any]], suffix: str) -> list[dict[str, Any]]:
    """A new published version copies the points with new ids (backend drafts.py)."""
    return [{**r, "id": f"{r['id']}-{suffix}"} for r in requirements]


# --- M1. Republication ---------------------------------------------------------------------------------------


async def test_m1_republication_without_a_chat_withdraws_the_basis_of_a_point_deleted_by_hand() -> None:
    profile = Profile()
    active = await profile.activate()
    # Version 2 of the booking assignment: the teacher deleted the point by hand, the new version has no chat.
    await profile.update("a-booking", turns=[], requirements=_new_ids([BOOKING_METHODOLOGY], "v2"), version=2)
    (preference,) = await profile.view.general(TEACHER)
    assert preference.id == active.id
    assert [c.assignment_id for c in preference.confirmations] == ["a-registration"]
    assert preference.state is PreferenceState.OBSERVED
    assert await profile.view.applicable(TEACHER, API) == []


async def test_m1_kept_point_and_an_unrelated_new_chat_keep_the_basis_across_new_item_ids() -> None:
    profile = Profile()
    active = await profile.activate()
    unrelated = [{"message_id": "m-b9", "role": "teacher", "text": "Поправь опечатку в первом пункте"}]
    await profile.update(
        "a-booking", turns=unrelated, requirements=_new_ids([BOOKING_METHODOLOGY, BOOKING_POINT], "v2"), version=2
    )
    (preference,) = await profile.view.applicable(TEACHER, API)
    assert preference.id == active.id and preference.independent_assignments == 2
    booking = next(c for c in preference.confirmations if c.assignment_id == "a-booking")
    assert (booking.version_number, booking.requirement_ids, booking.message_ids) == (2, ["r-b1-v2"], ["m-b2"])
    # Version 3: the chat source was lost on the way, but the same point (same wording) is still published.
    plain = {**BOOKING_POINT, "sources": [{"kind": "manual"}]}
    await profile.update("a-booking", turns=[], requirements=_new_ids([plain], "v3"), version=3)
    (preference,) = await profile.view.applicable(TEACHER, API)
    assert {c.assignment_id: c.version_number for c in preference.confirmations}["a-booking"] == 3


# --- M2. Subject details in the general profile --------------------------------------------------------------


async def test_m2_specific_merge_keeps_the_general_wording_and_the_detail_does_not_travel() -> None:
    profile = Profile()
    await profile.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS)
    (observed,) = await profile.view.general(TEACHER)

    turns = [{"message_id": "m-u1", "role": "teacher", "text": "После 409 на POST /users сверь GET /users"}]
    requirements = [
        {
            "id": "r-u1",
            "text": "После ответа 409 на POST /users список GET /users не изменился",
            "sources": [{"kind": "chat", "ref": "message:m-u1"}],
        }
    ]

    def script(ctx: dict[str, Any]) -> dict[str, Any]:
        known = ctx["known_preferences"][0]["id"]
        return {
            "observations": [
                {
                    "statement": "Сравнивать GET /users до и после ответа 409 на POST /users",
                    "applies_when": "POST /users вернул 409",
                    "action": "Добавить в проверку «GET /users» до и после",
                    "kind": "verification",
                    "scope": "general",
                    "signal": "request",
                    "message_ids": ["m-u1"],
                    "requirement_ids": ["r-u1"],
                    "matches_preference_id": known,
                }
            ]
        }

    await profile.update("a-users", turns=turns, requirements=requirements, model=ScriptedModel(script=script))
    (preference,) = await profile.view.applicable(TEACHER, DB)
    assert preference.id == observed.id and preference.scope is PreferenceScope.GENERAL
    assert preference.independent_assignments == 2
    assert (preference.statement, preference.applies_when, preference.action) == (
        observed.statement,
        observed.applies_when,
        observed.action,
    )
    assert all("/users" not in text and "409" not in text for text in (preference.statement, preference.action))


# --- M3. Parallel publications -------------------------------------------------------------------------------


def _barrier(parties: int) -> Callable[[], Awaitable[None]]:
    """Every task reads the profile only after all of them loaded their chats, before anyone writes."""
    arrived: list[int] = []
    ready = asyncio.Event()
    seen: set[int] = set()

    async def wait() -> None:
        task = id(asyncio.current_task())
        if task in seen:
            return  # Re-reads after a detected conflict are not held back.
        seen.add(task)
        arrived.append(task)
        if len(arrived) >= parties:
            ready.set()
        await ready.wait()

    return wait


async def test_m3_parallel_publications_reading_an_empty_profile_give_one_preference_with_two_bases() -> None:
    profile = Profile()
    barrier = _barrier(2)
    await asyncio.gather(
        profile.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS, before_load=barrier),
        profile.update("a-booking", turns=BOOKING, requirements=[BOOKING_POINT], before_load=barrier),
    )
    (preference,) = await profile.view.general(TEACHER)
    assert {c.assignment_id for c in preference.confirmations} == {"a-registration", "a-booking"}
    assert preference.state is PreferenceState.ACTIVE


async def test_m3_parallel_redelivery_gives_one_basis() -> None:
    profile = Profile()
    barrier = _barrier(2)
    await asyncio.gather(
        *(
            profile.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS, before_load=barrier)
            for _ in range(2)
        )
    )
    (preference,) = await profile.view.general(TEACHER)
    assert preference.independent_assignments == 1 and len(preference.confirmations) == 1


async def test_m3_stale_version_saved_after_the_newer_one_is_ignored() -> None:
    profile = Profile()
    newer_done = asyncio.Event()
    barrier = _barrier(2)

    async def newer() -> None:
        await profile.update(
            "a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS, version=2, before_load=barrier
        )
        newer_done.set()

    older = profile.update(
        "a-registration",
        turns=REGISTRATION,
        requirements=REGISTRATION_REQS,
        version=1,
        before_load=barrier,
        model=ScriptedModel(gate=newer_done),
    )
    results = await asyncio.gather(older, newer())
    assert results[0]["skipped"] == "stale_version"
    (preference,) = await profile.view.general(TEACHER)
    assert [(c.assignment_id, c.version_number) for c in preference.confirmations] == [("a-registration", 2)]


async def test_m3_concurrent_deletion_is_not_undone_by_a_task_that_read_the_profile_before_it() -> None:
    profile = Profile()
    deleted = asyncio.Event()
    waiting = asyncio.Event()
    booking = asyncio.create_task(
        profile.update(
            "a-booking", turns=BOOKING, requirements=[BOOKING_POINT], model=ScriptedModel(gate=deleted, entered=waiting)
        )
    )
    await waiting.wait()  # The booking task has read the (empty) profile and waits for the model.
    await profile.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS)
    (created,) = await profile.view.general(TEACHER)
    created.state = PreferenceState.DELETED
    created.version += 1
    async with profile.lock.hold(TEACHER):
        await profile.view.put(created)
    deleted.set()
    await booking
    stored = await profile.view.general(TEACHER)
    assert [(p.id, p.state) for p in stored] == [(created.id, PreferenceState.DELETED)]


# --- M4. Refusal and conflict in the chat --------------------------------------------------------------------

COURSE = {
    "mode": "message",
    "message_ref": "message:m1",
    "submission_format": "github",
    "use_methodology": False,
    "kind": None,
    "count": None,
    "teacher_id": TEACHER,
    "discipline_id": DB,
}
REFUSAL_POINT = "Добавь требование: запись на переполненный курс отклоняется"


class Chat:
    def __init__(self, profile: Profile, thread: str) -> None:
        self.profile = profile
        self.thread = thread
        self.saver = InMemorySaver()
        self.draft: list[dict[str, Any]] = []
        self.model = ScriptedModel()
        self.turn = 0

    async def say(self, text: str, *, use_memory: bool = True) -> dict[str, Any]:
        self.turn += 1
        deps = AssignmentDeps(**base_deps("assignment", model=self.model))
        if hasattr(deps, "profile_lock"):
            deps.profile_lock = self.profile.lock
        graph = build_assignment_graph(deps, self.saver, self.profile.store)
        request = {
            **COURSE,
            "text": text,
            "message_ref": f"message:{self.thread}-{self.turn}",
            "draft": {"requirements": self.draft, "questions": []},
            "use_memory": use_memory,
        }
        state = await graph.ainvoke({"request": request, "attempts": 0}, config(self.thread))
        self.apply(state.get("draft_event"))
        return state

    def apply(self, draft: dict[str, Any] | None) -> None:
        """What the backend does with the draft event (application/assignments/draft_ops.py)."""
        for op in (draft or {}).get("requirement_ops", []):
            if op["op"] == "add":
                self.draft.append(
                    {
                        "id": f"req-{len(self.draft) + 1}-{self.thread}",
                        "text": op["text"],
                        "check_hint": op.get("check_hint"),
                        "sources": op.get("sources", []),
                        "updated_by": "agent",
                    }
                )
            elif op["op"] == "update":
                for item in self.draft:
                    if item["id"] == op["requirement_id"]:
                        item.update({k: op[k] for k in ("text", "check_hint", "sources") if k in op})
                        item["updated_by"] = "agent"
            elif op["op"] == "remove":
                self.draft = [r for r in self.draft if r["id"] != op["requirement_id"]]

    def profile_points(self) -> list[dict[str, Any]]:
        return [r for r in self.draft if any(s["kind"] == "profile" for s in r.get("sources", []))]

    def offered(self) -> list[str]:
        """Preferences shown to the model in the last generation context."""
        contexts = [c for c in self.model.contexts if c.get("task") == "assignment_message"]
        return [p["ref"] for p in contexts[-1].get("teacher_preferences", [])] if contexts else []


async def test_m4_only_here_removes_the_suggestion_from_this_draft_and_keeps_it_elsewhere() -> None:
    profile = Profile()
    preference = await profile.activate()
    chat = Chat(profile, "only-here")
    chat.model.contexts = []
    await chat.say(REFUSAL_POINT)
    assert len(chat.profile_points()) == 1

    await chat.say("Только в этой работе не сравнивай состояние")
    assert chat.profile_points() == []
    stored = await profile.view.get(TEACHER, preference.id)
    assert stored is not None and stored.state is PreferenceState.ACTIVE
    await chat.say("Добавь требование: повторная запись на тот же курс отклоняется")
    assert chat.profile_points() == [] and chat.offered() == []

    other = Chat(profile, "other-draft")
    other.model.contexts = []
    await other.say(REFUSAL_POINT)
    assert len(other.profile_points()) == 1


async def test_m4_do_not_suggest_again_stops_future_application_immediately() -> None:
    profile = Profile()
    preference = await profile.activate()
    chat = Chat(profile, "revoke")
    chat.model.contexts = []
    await chat.say(REFUSAL_POINT)
    await chat.say("Больше не предлагай сравнение состояния")
    stored = await profile.view.get(TEACHER, preference.id)
    assert stored is not None and stored.state is PreferenceState.SUSPENDED
    # No publication needed: the next draft does not get it.
    other = Chat(profile, "after-revoke")
    other.model.contexts = []
    state = await other.say(REFUSAL_POINT)
    assert state["preferences"] == [] and other.profile_points() == []


async def test_m4_ambiguous_refusal_suspends_the_preference_and_asks_for_the_scope() -> None:
    profile = Profile()
    preference = await profile.activate()
    chat = Chat(profile, "ambiguous")
    chat.model.contexts = []
    await chat.say(REFUSAL_POINT)
    state = await chat.say("Не сравнивай состояние")
    assert "?" in state["reply"]
    stored = await profile.view.get(TEACHER, preference.id)
    assert stored is not None and stored.state is PreferenceState.SUSPENDED
    other = Chat(profile, "while-disputed")
    other.model.contexts = []
    await other.say(REFUSAL_POINT)
    assert other.profile_points() == []

    # The teacher clarifies: only in this assignment. The preference works again elsewhere, not here.
    await chat.say("Только в этой работе")
    stored = await profile.view.get(TEACHER, preference.id)
    assert stored is not None and stored.state is PreferenceState.ACTIVE
    await chat.say("Добавь требование: повторная запись на тот же курс отклоняется")
    assert chat.offered() == []
    later = Chat(profile, "after-clarification")
    later.model.contexts = []
    await later.say(REFUSAL_POINT)
    assert len(later.profile_points()) == 1


async def test_m4_point_deleted_from_the_draft_does_not_come_back_on_the_next_turn() -> None:
    profile = Profile()
    await profile.activate()
    chat = Chat(profile, "deleted-point")
    chat.model.contexts = []
    await chat.say(REFUSAL_POINT)
    chat.draft = [r for r in chat.draft if r not in chat.profile_points()]  # The teacher deletes it by hand.
    await chat.say("Добавь требование: повторная запись на тот же курс отклоняется")
    assert chat.profile_points() == [] and chat.offered() == []


# --- M5. Relevance and explanation ---------------------------------------------------------------------------


async def test_m5_read_only_assignment_does_not_get_the_state_preservation_preference() -> None:
    profile = Profile()
    await profile.activate()
    chat = Chat(profile, "read-only")
    chat.model.contexts = []
    state = await chat.say("Добавь требование: список участников курса возвращается с сортировкой по фамилии")
    assert len(state["preferences"]) == 1  # Loaded from the profile...
    assert chat.offered() == []  # ...but not offered for an assignment that changes nothing.
    assert chat.profile_points() == []

    writing = Chat(profile, "writing")
    writing.model.contexts = []
    await writing.say(REFUSAL_POINT)
    assert len(writing.offered()) == 1 and len(writing.profile_points()) == 1


async def test_m5_manual_edit_drops_the_stale_explanation_and_keeps_the_source() -> None:
    profile = Profile()
    preference = await profile.activate()
    chat = Chat(profile, "edited")
    chat.model.contexts = []
    await chat.say(REFUSAL_POINT)
    (point,) = chat.profile_points()
    profile_source = next(s for s in point["sources"] if s["kind"] == "profile")
    assert " Здесь: " in profile_source["label"]
    # The teacher rewrites the point by hand (backend adds the manual source).
    point.update(
        {
            "text": "Запись сверх лимита мест отклоняется, состав участников не меняется",
            "updated_by": "teacher",
            "sources": [*point["sources"], {"kind": "manual", "label": "Ручная правка"}],
        }
    )
    for use_memory in (True, False):
        state = await chat.say("Что ещё стоит проверить?", use_memory=use_memory)
        (refreshed,) = chat.profile_points()
        label = next(s for s in refreshed["sources"] if s["kind"] == "profile")
        assert label["ref"] == f"preference:{preference.id}@{preference.version}"
        assert " Здесь: " not in label["label"] and label["label"].startswith("Ваш подход")
        assert refreshed["text"].startswith("Запись сверх лимита") and any(
            s["kind"] == "manual" for s in refreshed["sources"]
        )
    assert state["draft_event"] is None  # Nothing stale is left: no repeated refresh.


# --- M6. Switching memory off and failures -------------------------------------------------------------------


def test_m6_reply_from_a_turn_with_memory_off_does_not_reach_analysis_through_a_neighbour() -> None:
    # load_turns keeps only a marker of the skipped teacher reply m-2; its text and the agent answer are dropped.
    turns = [
        {"message_id": "m-1", "role": "teacher", "text": "Сформируй требования по методичке"},
        {"message_id": "m-2", "role": "skipped"},
        {"message_id": "m-3", "role": "teacher", "text": "Что ещё добавить?"},
        {
            "message_id": "m-4",
            "role": "assistant",
            "text": "Добавил",
            "proposed": [{"op": "add", "text": "После отклонённого повтора список пользователей остался прежним"}],
        },
    ]
    request = ProfileUpdateRequest.model_validate(
        {
            "teacher_id": TEACHER,
            "discipline_id": API,
            "assignment_id": "a",
            "version_id": "v",
            "version_number": 1,
            "requirements": [
                {
                    "id": "r-1",
                    "text": "После отклонённого повтора список пользователей остался прежним",
                    "sources": [{"kind": "chat", "ref": "message:m-2"}],
                }
            ],
        }
    )
    observation = ObservationOut.model_validate(
        {
            "statement": STATEMENT,
            "applies_when": "Операция может отклонить запрос",
            "action": "Сравнить состояние до и после",
            "kind": "verification",
            "scope": "general",
            "signal": "request",
            "message_ids": ["m-1", "m-3"],
            "requirement_ids": ["r-1"],
        }
    )
    accepted, dropped = verify_observations([observation], request=request, turns=turns, known={})
    assert accepted == [] and dropped[0]["reason"] == "не подтверждено опубликованным требованием"


async def test_m6_assignment_chat_switching_memory_off_and_on_in_one_session() -> None:
    profile = Profile()
    await profile.activate()
    chat = Chat(profile, "switch")
    chat.model.contexts = []
    on = await chat.say(REFUSAL_POINT)
    assert len(on["preferences"]) == 1 and len(chat.profile_points()) == 1
    chat.draft = []
    off = await chat.say("Добавь требование: повторная запись на тот же курс отклоняется", use_memory=False)
    assert off["preferences"] == [] and chat.offered() == [] and chat.profile_points() == []
    last = chat.model.contexts[-1]
    assert not last.get("teacher_preferences") and not last.get("applied_preferences")
    assert not last.get("disputed_preferences")
    back = await chat.say("Добавь требование: отмена записи на курс отклоняется после начала")
    assert len(back["preferences"]) == 1  # Read again after the switch is back on.


@pytest.mark.parametrize(
    "failure",
    [ConnectionError("model is down"), None],
    ids=["unavailable", "invalid-output"],
)
async def test_m6_failed_analysis_leaves_the_profile_intact_and_a_retry_is_safe(failure: Exception | None) -> None:
    profile = Profile()
    await profile.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS)
    before = profile.dump()

    def broken(ctx: dict[str, Any]) -> dict[str, Any]:
        return {"observations": [{"statement": 1}]}

    model = ScriptedModel(failure=failure) if failure is not None else ScriptedModel(script=broken)
    with pytest.raises(type(failure) if failure is not None else StructuredOutputError):
        await profile.update("a-booking", turns=BOOKING, requirements=[BOOKING_POINT], model=model)
    assert profile.dump() == before

    for _ in range(2):  # After recovery the same publication is processed again, possibly twice.
        await profile.update("a-booking", turns=BOOKING, requirements=[BOOKING_POINT])
    (preference,) = await profile.view.general(TEACHER)
    assert [c.assignment_id for c in preference.confirmations] == ["a-registration", "a-booking"]
    assert preference.state is PreferenceState.ACTIVE


def test_general_observation_named_after_the_refusal_reason_is_sent_back() -> None:
    from skillproof_agents.application.graphs.profile.graph import ObservationsOut, narrow_generalizations

    def out(statement: str, scope: str = "general") -> ObservationsOut:
        return ObservationsOut.model_validate(
            {
                "observations": [
                    {
                        "statement": statement,
                        "applies_when": "При отклонённых операциях, которые могли изменить данные",
                        "action": "Добавить проверку сохранности состояния",
                        "kind": "verification",
                        "scope": scope,
                        "signal": "request",
                    }
                ]
            }
        )

    narrow = "Для операций создания, отклонённых из-за конфликта уникальности, проверять состояние данных"
    assert narrow_generalizations(out(narrow))
    assert narrow_generalizations(out(narrow, scope="subject")) == []
    assert narrow_generalizations(out("Для отклонённых операций проверять сохранность исходного состояния")) == []
