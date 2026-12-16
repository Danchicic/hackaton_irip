"""Teacher profile on a real model: relevance check before generation (M5) and refusal in the chat (M4)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from skillproof_agents.application.graphs.assignment.graph import AssignmentDeps, build_assignment_graph
from skillproof_agents.application.graphs.profile.store import ProfileStore
from skillproof_agents.domain.profile import (
    Confirmation,
    Preference,
    PreferenceKind,
    PreferenceScope,
    PreferenceState,
    preference_ref,
)
from skillproof_agents.infrastructure.db.locks import InProcessProfileLock
from skillproof_agents.infrastructure.llm.factory import OpenAIChatModelFactory
from tests.fakes.graphs import base_deps, config

pytestmark = pytest.mark.evals

NOW = datetime(2026, 12, 16, tzinfo=UTC)
PREFERENCE = Preference(
    id="p-state",
    teacher_id="t-eval",
    scope=PreferenceScope.GENERAL,
    kind=PreferenceKind.VERIFICATION,
    statement="Для отклонённых операций, которые могли изменить данные, проверять и отказ, и сохранность состояния",
    applies_when="Операция может отклонить запрос, который изменил бы данные",
    action="Добавить в способ проверки сравнение состояния до и после отклонённой операции",
    state=PreferenceState.ACTIVE,
    requires_state_change=True,
    confirmations=[Confirmation("a1", "d1", "v1", 1), Confirmation("a2", "d1", "v2", 1)],
    created_at=NOW,
    updated_at=NOW,
)


async def _turn(
    factory: OpenAIChatModelFactory, store: InMemoryStore, thread: str, text: str, draft: list[dict[str, Any]]
) -> dict[str, Any]:
    deps = AssignmentDeps(**base_deps("assignment", model=factory.create()), profile_lock=InProcessProfileLock())
    deps.structured_method = factory.structured_method
    request = {
        "mode": "message",
        "text": text,
        "draft": {"requirements": draft, "questions": []},
        "message_ref": f"message:{thread}-{len(draft)}",
        "use_methodology": False,
        "use_memory": True,
        "submission_format": "github",
        "kind": None,
        "count": None,
        "teacher_id": "t-eval",
        "discipline_id": "d-other",
    }
    return await build_assignment_graph(deps, InMemorySaver(), store).ainvoke(
        {"request": request, "attempts": 0}, config(thread)
    )


def _profile_ops(state: dict[str, Any]) -> list[dict[str, Any]]:
    ops = (state.get("draft_event") or {}).get("requirement_ops", [])
    return [op for op in ops if any(s["kind"] == "profile" for s in op.get("sources", []))]


async def test_read_only_assignment_skips_and_write_assignment_applies_the_preference(
    real_model_factory: OpenAIChatModelFactory,
) -> None:
    store = InMemoryStore()
    await ProfileStore(store).put(PREFERENCE)
    read_only = await _turn(
        real_model_factory,
        store,
        "eval-read",
        "Добавь требование: GET /courses/{id}/participants возвращает участников курса, отсортированных по "
        "фамилии. В этой работе API только читает данные, ничего не создаёт и не изменяет.",
        [],
    )
    assert read_only["selected_preferences"] == [] and _profile_ops(read_only) == []

    writing = await _turn(
        real_model_factory,
        store,
        "eval-write",
        "Добавь требование: POST /courses/{id}/enroll на заполненный курс отклоняется с 409. Состав участников "
        "можно получить через GET /courses/{id}/participants.",
        [],
    )
    assert [p["ref"] for p in writing["selected_preferences"]] == [preference_ref(PREFERENCE)]
    assert _profile_ops(writing)


async def test_do_not_suggest_again_suspends_the_preference(real_model_factory: OpenAIChatModelFactory) -> None:
    store = InMemoryStore()
    await ProfileStore(store).put(PREFERENCE)
    draft = [
        {
            "id": "req-1",
            "text": "Запись на заполненный курс отклоняется, состав участников не меняется",
            "check_hint": "POST /enroll → 409; GET /participants до и после совпадают",
            "sources": [
                {"kind": "chat", "ref": "message:m0"},
                {"kind": "profile", "ref": preference_ref(PREFERENCE), "label": "Ваш подход…"},
            ],
            "updated_by": "agent",
        }
    ]
    await _turn(
        real_model_factory, store, "eval-revoke", "Больше не предлагай сравнивать состояние до и после отказа", draft
    )
    stored = await ProfileStore(store).get("t-eval", PREFERENCE.id)
    assert stored is not None and stored.state is PreferenceState.SUSPENDED
