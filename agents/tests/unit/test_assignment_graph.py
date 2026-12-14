"""AssignmentAgent scenarios from docs/agents/assignment-agent.md."""

from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from skillproof_agents.application.graphs.assignment.graph import AssignmentDeps, build_assignment_graph
from tests.fakes.documents import fixture_ref
from tests.fakes.graphs import base_deps, config

RULE = {"rule_id": "rule-hash", "text": "Не возвращать хеш пароля в ответах API", "version": 1}


async def run_turn(request: dict[str, Any], *, memory: list[dict[str, Any]], saver: InMemorySaver) -> dict[str, Any]:
    async def list_memory() -> list[dict[str, Any]]:
        return memory

    async def search_memory(_query: str, limit: int) -> list[dict[str, Any]]:
        return memory[:limit]

    deps = AssignmentDeps(**base_deps("assignment"), list_memory=list_memory, search_memory=search_memory)
    graph = build_assignment_graph(deps, saver)
    base = {"message_ref": "message:m1", "submission_format": "github", "kind": None, "count": None}
    return await graph.ainvoke({"request": {**base, **request}, "attempts": 0}, config("session-1"))


def apply_ops(draft: list[dict[str, Any]], ops: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the backend does with a `draft` event."""
    result = [dict(r) for r in draft]
    for i, op in enumerate(ops):
        if op["op"] == "add":
            result.append(
                {
                    "id": f"req-{len(result) + 1 + i}",
                    "text": op["text"],
                    "check_hint": op.get("check_hint"),
                    "sources": op["sources"],
                    "updated_by": "agent",
                }
            )
        elif op["op"] == "remove":
            result = [r for r in result if r["id"] != op["requirement_id"]]
        else:
            for r in result:
                if r["id"] == op["requirement_id"]:
                    r.update({k: v for k, v in op.items() if k in ("text", "check_hint", "sources") and v})
    return result


async def test_requirements_from_methodology_and_memory_with_origin_then_manual_edit_survives() -> None:
    saver = InMemorySaver()
    methodology = fixture_ref("lab3_metodichka.pdf").model_dump()
    first = await run_turn(
        {
            "mode": "message",
            "text": "Собери требования",
            "draft": {},
            "use_methodology": True,
            "use_memory": True,
            "methodology": methodology,
        },
        memory=[RULE],
        saver=saver,
    )
    ops = first["draft_event"]["requirement_ops"]
    texts = {op["text"]: {s["kind"] for s in op["sources"]} for op in ops}
    assert texts["Возвращать 201 при регистрации"] == {"methodology"}
    assert texts["Возвращать 409 при повторной регистрации"] == {"methodology"}
    assert texts["Возвращать 401 при запросе списка пользователей без авторизации"] == {"methodology"}
    assert texts["Не возвращать хеш пароля в ответах API"] == {"memory"}

    draft = apply_ops([], ops)
    draft[1].update(
        {
            "text": "Возвращать 409 Conflict при повторной регистрации с тем же email",
            "updated_by": "teacher",
            "sources": [*draft[1]["sources"], {"kind": "manual"}],
        }
    )
    for kind in ("open", "closed"):
        result = await run_turn(
            {
                "mode": "questions",
                "text": "",
                "kind": kind,
                "count": 2,
                "draft": {"requirements": draft},
                "use_methodology": True,
                "use_memory": True,
                "methodology": methodology,
            },
            memory=[RULE],
            saver=saver,
        )
        event = result["draft_event"]
        assert event["requirement_ops"] == []
        assert len(event["questions"]) == 2 and {q["kind"] for q in event["questions"]} == {kind}
        for q in event["questions"]:
            assert q["reference_answer"]
            if kind == "closed":
                assert q["correct_option"] in q["options"]
    # Questions never touch requirements, so the manual wording is intact.
    assert draft[1]["text"].startswith("Возвращать 409 Conflict")


async def test_memory_off_adds_no_profile_rule() -> None:
    result = await run_turn(
        {
            "mode": "message",
            "text": "Собери требования",
            "draft": {},
            "use_methodology": True,
            "use_memory": False,
            "methodology": fixture_ref("lab3_metodichka.pdf").model_dump(),
        },
        memory=[RULE],
        saver=InMemorySaver(),
    )
    ops = result["draft_event"]["requirement_ops"]
    assert all(s["kind"] != "memory" for op in ops for s in op["sources"])
    assert "хеш" not in " ".join(op["text"] for op in ops)


async def test_explicit_edit_changes_only_the_named_requirement() -> None:
    draft = [
        {"id": "a", "text": "Возвращать 201 при регистрации", "sources": [], "updated_by": "agent"},
        {"id": "b", "text": "Ручной пункт", "sources": [{"kind": "manual"}], "updated_by": "teacher"},
    ]
    result = await run_turn(
        {
            "mode": "message",
            "text": "Измени требование 2: Возвращать 400 при пустом email",
            "draft": {"requirements": draft},
            "use_methodology": False,
            "use_memory": False,
            "methodology": None,
        },
        memory=[],
        saver=InMemorySaver(),
    )
    ops = result["draft_event"]["requirement_ops"]
    assert [(o["op"], o["requirement_id"]) for o in ops] == [("update", "b")]
