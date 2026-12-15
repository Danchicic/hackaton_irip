"""Teacher preference profile: activation after two assignments, scopes, revocation, deletion and reading.

docs/specs/skillproof-long-term-memory.md, "Проверки и приёмка". The model is the deterministic fake.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from skillproof_agents.application.dto import ProfileUpdateRequest, PublishedRequirement
from skillproof_agents.application.graphs.assignment.graph import AssignmentDeps, build_assignment_graph
from skillproof_agents.application.graphs.common.llm import TokenUsage
from skillproof_agents.application.graphs.profile.graph import (
    ObservationOut,
    ProfileDeps,
    build_profile_graph,
    too_specific,
    verify_observations,
)
from skillproof_agents.application.graphs.profile.store import ProfileStore
from skillproof_agents.application.prompts import load_prompt
from skillproof_agents.domain.profile import (
    Confirmation,
    Preference,
    PreferenceKind,
    PreferenceScope,
    PreferenceState,
)
from skillproof_agents.infrastructure.db.locks import InProcessProfileLock
from skillproof_agents.infrastructure.llm.fake.model import FakeChatModel
from tests.fakes.graphs import base_deps, config

TEACHER, OTHER_TEACHER = "t-1", "t-2"
API, DB = "d-api", "d-db"
NOW = datetime(2026, 12, 15, tzinfo=UTC)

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
BOOKING_REQS: list[dict[str, Any]] = [
    {
        "id": "r-b1",
        "text": "После отказа во второй брони владелец места остался прежним",
        "check_hint": None,
        "sources": [{"kind": "chat", "ref": "message:m-b2"}],
    }
]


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
        teacher: str = TEACHER,
    ) -> dict[str, Any]:
        self.turns[assignment] = turns

        async def load_turns(request: ProfileUpdateRequest) -> list[dict[str, Any]]:
            return self.turns[request.assignment_id]

        deps = ProfileDeps(
            model=FakeChatModel(),
            structured_method="function_calling",
            prompt=load_prompt("profile"),
            usage=TokenUsage(1_000_000),
            load_turns=load_turns,
            lock=self.lock,
            now=lambda: NOW,
            run_id=uuid4(),
        )
        request = ProfileUpdateRequest(
            teacher_id=teacher,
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


async def test_one_assignment_is_only_an_observation_second_activates_one_general_preference() -> None:
    profile = Profile()
    first = await profile.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS)
    assert [p["state"] for p in first["preferences"]] == ["observed"]
    assert await profile.view.applicable(TEACHER, API) == []

    second = await profile.update("a-booking", turns=BOOKING, requirements=BOOKING_REQS)
    assert len(second["preferences"]) == 1
    (preference,) = await profile.view.applicable(TEACHER, API)
    assert preference.scope is PreferenceScope.GENERAL
    assert preference.independent_assignments == 2
    assert {c.assignment_id for c in preference.confirmations} == {"a-registration", "a-booking"}
    assert preference.confirmations[0].message_ids == ["m-a3"]
    # General preference reaches another discipline of the same teacher, never another teacher.
    assert [p.id for p in await profile.view.applicable(TEACHER, DB)] == [preference.id]
    assert await profile.view.applicable(OTHER_TEACHER, DB) == []


async def test_repeats_republication_and_redelivery_give_one_confirmation_per_assignment() -> None:
    profile = Profile()
    repeated = [*REGISTRATION, {"message_id": "m-a4", "role": "teacher", "text": "И ещё раз: сравни до и после"}]
    await profile.update("a-registration", turns=repeated, requirements=REGISTRATION_REQS)
    await profile.update("a-registration", turns=repeated, requirements=REGISTRATION_REQS)
    await profile.update("a-registration", turns=repeated, requirements=REGISTRATION_REQS, version=2)
    (preference,) = await profile.view.general(TEACHER)
    assert preference.state is PreferenceState.OBSERVED
    assert preference.independent_assignments == 1
    # A late task for the older version is ignored.
    late = await profile.update("a-registration", turns=repeated, requirements=REGISTRATION_REQS, version=1)
    assert late["skipped"] == "stale_version"


async def test_agreement_one_off_and_unconfirmed_requests_give_no_confirmation() -> None:
    profile = Profile()
    agree = [{"message_id": "m1", "role": "teacher", "text": "Подходит, публикую"}]
    assert (await profile.update("a1", turns=agree, requirements=REGISTRATION_REQS))["preferences"] == []
    one_off = [{"message_id": "m2", "role": "teacher", "text": "Только в этой работе сравни до и после"}]
    result = await profile.update("a2", turns=one_off, requirements=REGISTRATION_REQS)
    assert result["preferences"] == [] and "one_off" in result["dropped"][0]["reason"]
    # The teacher asked, but the published version has no such point (the request was cancelled).
    cancelled = await profile.update("a3", turns=REGISTRATION, requirements=REGISTRATION_REQS[:1])
    assert cancelled["preferences"] == []
    assert await profile.view.general(TEACHER) == []


async def test_deleted_preference_is_not_restored_and_revocation_stops_application() -> None:
    profile = Profile()
    await profile.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS)
    await profile.update("a-booking", turns=BOOKING, requirements=BOOKING_REQS)
    (preference,) = await profile.view.applicable(TEACHER, API)

    revoke = [{"message_id": "m-c1", "role": "teacher", "text": "Больше не предлагай сравнение состояния"}]
    await profile.update("a-course", turns=revoke, requirements=[])
    stored = await profile.view.get(TEACHER, preference.id)
    assert stored is not None and stored.state is PreferenceState.SUSPENDED
    assert await profile.view.applicable(TEACHER, API) == []

    stored.state = PreferenceState.DELETED
    await profile.view.put(stored)
    await profile.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS, version=3)
    after = await profile.view.get(TEACHER, preference.id)
    assert after is not None and after.state is PreferenceState.DELETED
    assert [p.state for p in await profile.view.general(TEACHER)] == [PreferenceState.DELETED]


def _observation(**overrides: Any) -> ObservationOut:
    data: dict[str, Any] = {
        "statement": "Проверять состав ответа на запрещённые поля",
        "applies_when": "Ответ содержит данные пользователя",
        "action": "Добавить проверку состава ответа",
        "kind": "verification",
        "scope": "general",
        "signal": "request",
        "message_ids": ["m-a3"],
        "requirement_ids": ["r-a2"],
        "matches_preference_id": None,
    }
    return ObservationOut.model_validate({**data, **overrides})


def _request(requirements: list[dict[str, Any]] = REGISTRATION_REQS) -> ProfileUpdateRequest:
    return ProfileUpdateRequest.model_validate(
        {
            "teacher_id": TEACHER,
            "discipline_id": API,
            "assignment_id": "a",
            "version_id": "v",
            "version_number": 1,
            "requirements": requirements,
        }
    )


def test_verify_keeps_only_teacher_evidence_and_downgrades_specific_general_wording() -> None:
    accepted, dropped = verify_observations(
        [
            _observation(),
            _observation(message_ids=["m-a2"]),  # assistant reply is not the teacher's signal
            _observation(message_ids=["m-unknown"]),  # message from a turn with the profile switched off
            _observation(statement="Не возвращать password_hash в ответе /users"),
        ],
        request=_request(),
        turns=REGISTRATION,
        known={},
    )
    assert [a["scope"] for a in accepted] == ["general", "subject"]
    assert len(dropped) == 2
    assert too_specific("HTTP 409 при повторе") and not too_specific("Проверять состав ответа API")


def test_point_added_from_the_preference_itself_does_not_confirm_it() -> None:
    preference = Preference(
        id="p-1",
        teacher_id=TEACHER,
        scope=PreferenceScope.GENERAL,
        kind=PreferenceKind.VERIFICATION,
        statement="s",
        applies_when="w",
        action="a",
        created_at=NOW,
        updated_at=NOW,
    )
    requirements = [
        {"id": "r-x", "text": "t", "sources": [{"kind": "profile", "ref": "preference:p-1@1"}]},
    ]
    accepted, dropped = verify_observations(
        [_observation(requirement_ids=["r-x"], matches_preference_id="p-1")],
        request=_request(requirements),
        turns=REGISTRATION,
        known={"p-1": preference},
    )
    assert accepted == [] and dropped[0]["reason"] == "не подтверждено опубликованным требованием"


async def test_subject_preference_stays_in_its_discipline() -> None:
    profile = Profile()
    subject = Preference(
        id="p-subject",
        teacher_id=TEACHER,
        scope=PreferenceScope.SUBJECT,
        discipline_id=API,
        kind=PreferenceKind.VERIFICATION,
        statement="Проверять состав ответа на запрещённые поля пользователя",
        applies_when="Ответ содержит данные пользователя",
        action="Добавить проверку состава ответа",
        state=PreferenceState.ACTIVE,
        confirmations=[Confirmation("a1", API, "v1", 1), Confirmation("a2", API, "v2", 1)],
        created_at=NOW,
        updated_at=NOW,
    )
    await profile.view.put(subject)
    assert [p.id for p in await profile.view.applicable(TEACHER, API)] == ["p-subject"]
    assert await profile.view.applicable(TEACHER, DB) == []
    assert await profile.view.applicable(OTHER_TEACHER, API) == []


METHODOLOGY_COURSE = {
    "mode": "message",
    "text": "Сформируй требования по методичке",
    "message_ref": "message:m1",
    "submission_format": "github",
    "draft": {},
    "use_methodology": False,
    "kind": None,
    "count": None,
    "teacher_id": TEACHER,
    "discipline_id": DB,
}


async def _course_turn(store: InMemoryStore, *, use_memory: bool, text: str) -> dict[str, Any]:
    deps = AssignmentDeps(**base_deps("assignment"))
    graph = build_assignment_graph(deps, InMemorySaver(), store)
    request = {**METHODOLOGY_COURSE, "use_memory": use_memory, "text": text}
    return await graph.ainvoke({"request": request, "attempts": 0}, config(f"s-{use_memory}"))


async def test_assignment_agent_applies_active_preference_with_explained_source_only_when_memory_on() -> None:
    profile = Profile()
    await profile.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS)
    await profile.update("a-booking", turns=BOOKING, requirements=BOOKING_REQS)
    (preference,) = await profile.view.applicable(TEACHER, DB)

    text = "Добавь требование: запись на переполненный курс отклоняется"
    state = await _course_turn(profile.store, use_memory=True, text=text)
    assert [p["id"] for p in state["preferences"]] == [preference.id]
    sources = [s for op in state["draft_event"]["requirement_ops"] for s in op.get("sources", [])]
    profile_sources = [s for s in sources if s["kind"] == "profile"]
    assert profile_sources and profile_sources[0]["ref"] == f"preference:{preference.id}@{preference.version}"
    assert profile_sources[0]["label"].startswith("Ваш подход, подтверждённый в 2 заданиях")
    assert "Здесь: сравнить состояние до и после отказа" in profile_sources[0]["label"]

    off = await _course_turn(profile.store, use_memory=False, text=text)
    assert off["preferences"] == []
    off_sources = [s for op in (off["draft_event"] or {}).get("requirement_ops", []) for s in op.get("sources", [])]
    assert all(s["kind"] != "profile" for s in off_sources)


def test_requirement_not_produced_by_the_reply_does_not_confirm_it() -> None:
    # r-a1 came from the methodology before the teacher's question: it is not evidence of the request.
    accepted, dropped = verify_observations(
        [_observation(requirement_ids=["r-a1"])], request=_request(), turns=REGISTRATION, known={}
    )
    assert accepted == []
    assert dropped[0]["reason"] == "не подтверждено опубликованным требованием"
    # A later agent proposal whose check survived publication links the requirement to the reply.
    turns = [
        *REGISTRATION,
        {
            "message_id": "m-a4",
            "role": "assistant",
            "text": "Добавил",
            "proposed": [{"op": "update", "check_hint": "Отправить повтор и проверить 409"}],
        },
    ]
    requirements = [
        {
            "id": "r-a1",
            "text": "Повтор отклоняется",
            "check_hint": "Отправить повтор и проверить 409.",
            "sources": [{"kind": "methodology", "ref": "s3"}],
        }
    ]
    accepted, _ = verify_observations(
        [_observation(requirement_ids=["r-a1"])], request=_request(requirements), turns=turns, known={}
    )
    assert [a["requirement_ids"] for a in accepted] == [["r-a1"]]


async def test_merged_observation_rewords_preference_unless_the_teacher_edited_it() -> None:
    from skillproof_agents.infrastructure.llm.fake.profile import STATEMENT

    for edited, expected in ((False, "Добавить в способ проверки"), (True, "Моя формулировка")):
        profile = Profile()
        await profile.view.put(
            Preference(
                id="p-1",
                teacher_id=TEACHER,
                scope=PreferenceScope.GENERAL,
                kind=PreferenceKind.VERIFICATION,
                statement=STATEMENT,
                applies_when="w",
                action="Моя формулировка",
                edited_by_teacher=edited,
                confirmations=[Confirmation("a-old", API, "v", 1)],
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await profile.update("a-booking", turns=BOOKING, requirements=BOOKING_REQS)
        stored = await profile.view.get(TEACHER, "p-1")
        assert stored is not None
        assert stored.state is PreferenceState.ACTIVE
        assert stored.action.startswith(expected)


def test_published_profile_point_edited_by_hand_does_not_add_a_confirmation() -> None:
    preference = Preference(
        id="p-1",
        teacher_id=TEACHER,
        scope=PreferenceScope.GENERAL,
        kind=PreferenceKind.VERIFICATION,
        statement="s",
        applies_when="w",
        action="a",
        created_at=NOW,
        updated_at=NOW,
    )
    turns = [{"message_id": "m-c1", "role": "teacher", "text": "Сформируй требования по методичке"}]
    requirements = [
        {
            "id": "r-c4",
            "text": "Состав участников остаётся прежним",
            "sources": [{"kind": "profile", "ref": "preference:p-1@3"}, {"kind": "manual"}],
        }
    ]
    accepted, _ = verify_observations(
        [_observation(message_ids=["m-c1"], requirement_ids=["r-c4"], matches_preference_id="p-1")],
        request=_request(requirements),
        turns=turns,
        known={"p-1": preference},
    )
    assert accepted == []


async def test_republication_without_the_point_withdraws_the_assignment_and_deactivates() -> None:
    profile = Profile()
    await profile.update("a-registration", turns=REGISTRATION, requirements=REGISTRATION_REQS)
    await profile.update("a-booking", turns=BOOKING, requirements=BOOKING_REQS)
    (active,) = await profile.view.applicable(TEACHER, API)
    # Version 2 of the booking assignment: the teacher removed the point and the reply from the chat.
    plain = [{"message_id": "m-b1", "role": "teacher", "text": "Требования по методичке"}]
    await profile.update("a-booking", turns=plain, requirements=[], version=2)
    (preference,) = await profile.view.general(TEACHER)
    assert preference.id == active.id
    assert {c.assignment_id for c in preference.confirmations} == {"a-registration"}
    assert preference.state is PreferenceState.OBSERVED
    assert await profile.view.applicable(TEACHER, API) == []
