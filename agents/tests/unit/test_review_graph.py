"""ReviewAgent scenarios from docs/agents/review-agent.md on the fake model and fake sandbox."""

import json
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from skillproof_agents.application.graphs.review.graph import ReviewDeps, build_review_graph
from skillproof_agents.application.reviews.question_binding import bind_to_code
from skillproof_agents.infrastructure.llm.fake.common import evidence_for, extract_context, observations
from skillproof_agents.infrastructure.llm.fake.model import FakeChatModel
from skillproof_agents.infrastructure.sandbox.fake import FAKE_HASH, FakeSandboxClient, SyntheticApp
from tests.fakes.documents import fixture_ref
from tests.fakes.graphs import base_deps, config

REQUIREMENTS = [
    {"id": "r1", "text": "Возвращать 201 при регистрации"},
    {"id": "r2", "text": "Возвращать 409 при повторной регистрации"},
    {"id": "r3", "text": "Возвращать 401 при запросе списка пользователей без авторизации"},
    {"id": "r4", "text": "Не возвращать хеш пароля в ответах API"},
]


async def run_review(request: dict[str, Any], sandbox: FakeSandboxClient | None) -> tuple[dict[str, Any], ReviewDeps]:
    deps = ReviewDeps(**base_deps("review"), sandbox=sandbox)
    graph = build_review_graph(deps, InMemorySaver())
    state = await graph.ainvoke({"request": request}, config(str(deps.run_id)))
    return state, deps


def github_request() -> dict[str, Any]:
    return {"submission_format": "github", "requirements": REQUIREMENTS, "scenarios": [], "document": None}


async def test_statuses_pass_but_hash_leak_is_reported_with_handler_and_hidden_value() -> None:
    state, deps = await run_review(github_request(), FakeSandboxClient())
    teacher = state["result"]["teacher"]
    by_id = {r["requirement_id"]: r for r in teacher["requirements"]}
    assert [by_id[r]["status"] for r in ("r1", "r2", "r3")] == ["passed", "passed", "passed"]
    assert by_id["r4"]["status"] == "failed"
    assert "password_hash" in by_id["r4"]["explanation"] and "app/main.py" in by_id["r4"]["explanation"]
    cited = {e["id"]: e for e in teacher["evidence"] if e["id"] in by_id["r4"]["evidence_ids"]}
    assert {e["kind"] for e in cited.values()} == {"http", "file"}
    assert FAKE_HASH not in json.dumps(state["result"], ensure_ascii=False)
    assert teacher["requirements_passed"] == 3 and state["status"] == "completed"
    assert all(q["reference_answer"] for q in teacher["individual_questions"])
    assert [f["requirement_id"] for f in state["result"]["student"]["feedback"]] == ["r4"]
    # Every cited evidence id was issued by a tool in this run.
    issued = {str(e.id) for e in deps.journal.evidence}  # type: ignore[attr-defined]
    assert all(eid in issued for r in teacher["requirements"] for eid in r["evidence_ids"])


async def test_unavailable_sandbox_leaves_requirements_not_checked_and_run_partial() -> None:
    state, _ = await run_review(github_request(), FakeSandboxClient(unavailable="503 sandbox.not_ready"))
    teacher = state["result"]["teacher"]
    assert {r["status"] for r in teacher["requirements"]} == {"not_checked"}
    assert state["status"] == "partial" and "сбоя инструментов" in teacher["partial_reason"]
    assert state["result"]["student"]["feedback"] == []


async def test_document_review_cites_pages_and_never_calls_vm() -> None:
    sandbox = FakeSandboxClient()
    request = {
        "submission_format": "file",
        "document": fixture_ref("otchet_lab3.pdf").model_dump(),
        "requirements": [
            {"id": "d1", "text": "Описана архитектура приложения"},
            {"id": "d2", "text": "Возвращать 201 при регистрации"},
        ],
        "scenarios": [],
    }
    state, _ = await run_review(request, sandbox)
    teacher = state["result"]["teacher"]
    by_id = {r["requirement_id"]: r for r in teacher["requirements"]}
    assert by_id["d1"]["status"] == "passed"
    assert "стр. 2" in by_id["d1"]["explanation"]
    # The author's claim about running the app does not confirm the run.
    assert by_id["d2"]["status"] == "not_checked"
    assert sandbox.calls == []
    assert all(e["kind"] == "page" for e in teacher["evidence"])


class JsonSummaryModel(FakeChatModel):
    """Real models sometimes echo the JSON context instead of writing the summary."""

    async def _agenerate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        if extract_context(messages).get("task") == "teacher_summary":
            reply = json.dumps({"criteria": [{"id": "r1", "status": "passed"}], "individual_questions": []})
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=reply))])
        return await super()._agenerate(messages, stop, run_manager, **kwargs)


async def test_json_reply_is_not_stored_as_teacher_summary() -> None:
    deps = ReviewDeps(**base_deps("review", model=JsonSummaryModel()), sandbox=FakeSandboxClient())
    state = await build_review_graph(deps, InMemorySaver()).ainvoke(
        {"request": github_request()}, config(str(deps.run_id))
    )
    summary = state["result"]["teacher"]["summary"]
    assert summary == "Выполнено 3 из 4 требований."
    assert state["summary"] == summary


async def test_approved_scenario_runs_with_its_own_result_for_teacher_only() -> None:
    request = github_request()
    request["scenarios"] = [
        {
            "id": "sc1",
            "title": "Повторная регистрация возвращает 409",
            "conditions": "Приложение запущено",
            "steps": ["POST /register с новым email", "POST /register с тем же email"],
            "expected": "Второй запрос возвращает статус 409",
        }
    ]
    state, deps = await run_review(request, FakeSandboxClient())
    teacher = state["result"]["teacher"]
    [scenario] = teacher["scenarios"]
    assert scenario["scenario_id"] == "sc1" and scenario["status"] == "passed"
    issued = {str(e.id) for e in deps.journal.evidence}  # type: ignore[attr-defined]
    assert scenario["evidence_ids"] and set(scenario["evidence_ids"]) <= issued
    assert "sc1" not in json.dumps(state["result"]["student"], ensure_ascii=False)
    assert len(teacher["requirements"]) == len(REQUIREMENTS)


SCENARIO_409 = {
    "id": "sc1",
    "title": "Повторная регистрация возвращает 409",
    "conditions": "Приложение запущено",
    "steps": ["POST /register с новым email", "POST /register с тем же email"],
    "expected": "Второй запрос возвращает статус 409",
}


async def test_control_submission_accepting_duplicates_fails_the_approved_scenario() -> None:
    """Story 4: the same approved scenario gives a different result on the control submission (repeat → 201)."""
    request = {**github_request(), "scenarios": [SCENARIO_409]}
    control = FakeSandboxClient(app=SyntheticApp(leak_hash=False, allow_duplicates=True))
    state, deps = await run_review(request, control)
    [scenario] = state["result"]["teacher"]["scenarios"]
    assert scenario["status"] == "failed"
    issued = {str(e.id): e for e in deps.journal.evidence}  # type: ignore[attr-defined]
    cited = [issued[eid].ref for eid in scenario["evidence_ids"]]
    assert "POST /register → 201" in cited and "POST /register → 409" not in cited


async def test_scenario_without_a_run_is_not_checked_never_passed() -> None:
    request = {**github_request(), "scenarios": [SCENARIO_409]}
    state, _ = await run_review(request, FakeSandboxClient(unavailable="503 sandbox.not_ready"))
    [scenario] = state["result"]["teacher"]["scenarios"]
    assert scenario["status"] == "not_checked" and scenario["evidence_ids"] == []


async def test_individual_questions_point_at_the_code_of_this_work() -> None:
    state, deps = await run_review(github_request(), FakeSandboxClient())
    questions = state["result"]["teacher"]["individual_questions"]
    files = {e.ref.split(":")[0] for e in deps.journal.evidence if e.kind.value == "file"}  # type: ignore[attr-defined]
    bound = [q for q in questions if q["requirement_id"] == "r4"]
    assert bound and all(any(path in q["basis"] for path in files) for q in bound)


def test_question_basis_gets_the_file_of_its_requirement_from_tool_evidence() -> None:
    requirements = [
        {
            "id": "r4",
            "evidence": [
                {"kind": "http", "ref": "POST /register → 201"},
                {"kind": "file", "ref": "app/server.py:60-73"},
            ],
        },
        {"id": "r1", "evidence": [{"kind": "http", "ref": "POST /register → 201"}]},
    ]
    questions = [
        {
            "text": "Почему ответ содержит хеш?",
            "basis": "Ответ регистрации отдаёт password_hash",
            "requirement_id": "r4",
        },
        {"text": "Где формируется ответ?", "basis": "См. app/server.py:72", "requirement_id": "r4"},
        {"text": "Как устроен 201?", "basis": "Регистрация", "requirement_id": "r1"},
    ]
    bound = bind_to_code(questions, requirements)
    assert bound[0]["basis"] == "Ответ регистрации отдаёт password_hash. Код: app/server.py:60-73"
    assert bound[1]["basis"] == "См. app/server.py:72"
    # r1 has no file of its own: its check hit the same request as r4, so the question points at r4's code.
    assert bound[2]["basis"] == "Регистрация. Код: app/server.py:60-73"

    lone = [{"id": "r9", "evidence": [{"kind": "http", "ref": "GET /users → 401"}]}, *requirements]
    question = {"text": "Как проверяется токен?", "basis": "GET /users", "requirement_id": "r9"}
    assert bind_to_code([question], lone)[0]["basis"] == "GET /users. Код работы: app/server.py:60-73"
    assert bind_to_code([question], lone[:1])[0]["basis"] == "GET /users"  # no file read at all: nothing to cite


def test_scenario_result_without_surviving_evidence_is_not_a_success() -> None:
    from skillproof_agents.application.graphs.review.graph import _scenario_results

    state: Any = {
        "request": {"submission_format": "github", "scenarios": [SCENARIO_409, {**SCENARIO_409, "id": "sc2"}]},
        "scenario_results": [
            {"scenario_id": "sc1", "title": "t", "status": "passed", "explanation": "ok", "evidence_ids": ["gone"]},
        ],
    }
    first, missing = _scenario_results(state, valid_evidence={"kept"})
    assert first["status"] == "not_checked"
    assert first["evidence_ids"] == []
    assert missing["status"] == "not_checked"


async def test_no_scenarios_still_reaches_finalize() -> None:
    state, _ = await run_review(github_request(), FakeSandboxClient())
    assert state["result"]["teacher"]["scenarios"] == []


def test_only_secret_requirements_are_rechecked_against_leak_facts() -> None:
    from skillproof_agents.application.graphs.review.graph import is_disclosure_requirement

    assert is_disclosure_requirement("Ответы API не содержат пароль или его хеш")
    assert is_disclosure_requirement("Не возвращать password_hash")
    assert not is_disclosure_requirement("Повторная регистрация с тем же email возвращает HTTP 409")
    assert not is_disclosure_requirement("GET /users без авторизации возвращает HTTP 401")


class BranchMissesLeakModel(FakeChatModel):
    """Like the live runs: the secrets branch probes a safe or a non-existent endpoint and says `passed` or
    `not_checked`; the leak is caught only by the cross-check against another branch's POST /register response."""

    branch_status: str = "passed"

    async def _agenerate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> ChatResult:
        from skillproof_agents.infrastructure.llm.fake.brain import _tool_call

        ctx = extract_context(messages)
        tools = [t["function"]["name"] for t in kwargs.get("tools") or []]
        structured = len(tools) == 1 and tools[0][:1].isupper()
        if ctx.get("task") == "check_requirement" and ctx["requirement"]["id"] == "r4":
            if structured:
                args = {
                    "status": self.branch_status,
                    "explanation": "Ответ проверенного эндпоинта хеша не содержит",
                    "evidence_ids": [],
                    "assumptions": [],
                }
                args["evidence_ids"] = evidence_for(observations(messages), "app_http_request")[:1]
                return ChatResult(generations=[ChatGeneration(message=_tool_call(tools[0], args))])
            if not any(getattr(m, "type", "") == "tool" for m in messages):
                call = _tool_call("app_http_request", {"method": "GET", "path": "/users"})
                return ChatResult(generations=[ChatGeneration(message=call)])
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="Достаточно."))])
        if ctx.get("task") == "cross_check_requirement":
            if structured:
                args = {
                    "status": "failed",
                    "explanation": "POST /register отдаёт password_hash",
                    "evidence_ids": [ctx["run_facts"][0]["id"]],
                    "assumptions": [],
                }
                return ChatResult(generations=[ChatGeneration(message=_tool_call(tools[0], args))])
            if tools and not any(getattr(m, "type", "") == "tool" for m in messages):
                call = _tool_call("repo_search", {"pattern": "password_hash", "path": "."})
                return ChatResult(generations=[ChatGeneration(message=call)])
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="Место найдено."))])
        return await super()._agenerate(messages, stop, run_manager, **kwargs)


@pytest.mark.parametrize("branch_status", ["passed", "not_checked"])
async def test_leak_caught_by_cross_check_still_points_to_the_code(branch_status: str) -> None:
    model = BranchMissesLeakModel()
    model.branch_status = branch_status
    deps = ReviewDeps(**base_deps("review", model=model), sandbox=FakeSandboxClient())
    state = await build_review_graph(deps, InMemorySaver()).ainvoke(
        {"request": github_request()}, config(str(deps.run_id))
    )
    teacher = state["result"]["teacher"]
    r4 = next(r for r in teacher["requirements"] if r["requirement_id"] == "r4")
    assert r4["status"] == "failed"
    cited = {e["kind"] for e in teacher["evidence"] if e["id"] in r4["evidence_ids"]}
    assert cited == {"http", "file"}  # remark -> criterion -> file and lines


def test_scenario_emails_become_fresh_for_the_run_and_stay_consistent() -> None:
    from skillproof_agents.application.graphs.review.graph import with_fresh_emails

    scenario = {
        "id": "sc1",
        "title": "Повторная регистрация",
        "conditions": "Работа запущена.",
        "steps": [
            "Отправить POST /register с email e2e-1@example.test и паролем Secret-pass-1.",
            "Повторно отправить POST /register с тем же email E2E-1@example.test.",
            "Зарегистрировать второго пользователя other@example.test.",
        ],
        "expected": "201 для e2e-1@example.test, затем 409.",
    }
    fresh = with_fresh_emails(scenario, "abcd1234")
    assert fresh["steps"][0].count("user-abcd1234-s1@example.test") == 1
    assert "user-abcd1234-s1@example.test" in fresh["steps"][1]
    assert "user-abcd1234-s2@example.test" in fresh["steps"][2]
    assert "user-abcd1234-s1@example.test" in fresh["expected"]
    assert "e2e-1@example.test" not in str(fresh).lower()
    assert fresh["title"] == scenario["title"]
    assert fresh["id"] == "sc1"


def test_fallback_remark_names_the_requirement_without_code_or_reference_answer() -> None:
    from skillproof_agents.application.graphs.review.graph import fallback_remark
    from skillproof_agents.application.reviews.result import feedback_violations

    text = "Ни один ответ API не содержит пароль пользователя или его хеш."
    item = fallback_remark("r1", text, ["Ответ регистрации возвращает поле с хешем пароля"])
    assert item["requirement_id"] == "r1"
    assert "Ни один ответ API не содержит пароль пользователя или его хеш" in item["text"]
    assert feedback_violations([item], {"r1"}, []) == []

    # The requirement wording itself repeats a reference answer: the remark stays generic.
    leaky = fallback_remark("r1", text, [f"Эталон: {text}"])
    assert text not in leaky["text"]
    assert feedback_violations([leaky], {"r1"}, [f"Эталон: {text}"]) == []
