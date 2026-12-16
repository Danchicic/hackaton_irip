"""ReviewAgent graph.

prepare -> survey -> check_requirement (parallel via Send) -> verify_evidence -> questions
-> feedback -> finalize
"""

import hashlib
import operator
import re
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

import structlog
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send

from skillproof_agents.application.dto import DocumentRef, is_code_format
from skillproof_agents.application.graphs.common.deps import GraphDeps
from skillproof_agents.application.graphs.common.llm import (
    StructuredOutputError,
    context_message,
    invoke_structured,
    invoke_text,
    run_tool_loop,
)
from skillproof_agents.application.graphs.review.schemas import (
    IndividualQuestionsOut,
    StudentFeedbackOut,
    VerdictOut,
)
from skillproof_agents.application.interfaces.documents import DocumentError
from skillproof_agents.application.interfaces.sandbox import SandboxClient
from skillproof_agents.application.reviews.question_binding import QUESTIONS_INSTRUCTION, bind_to_code
from skillproof_agents.application.reviews.result import build_review_result, feedback_violations
from skillproof_agents.application.tools.app import SECRET_FIELDS_NOTE
from skillproof_agents.application.tools.base import ToolContext, WorkspaceChanges
from skillproof_agents.application.tools.executor import ToolExecutor
from skillproof_agents.application.tools.registry import submission_toolset
from skillproof_agents.domain.review import RequirementStatus, RequirementVerdict, enforce_evidence
from skillproof_agents.domain.tools import EvidenceKind

TOOL_FAILURE_PREFIX = "Не проверено из-за сбоя инструмента"
SUMMARY_INSTRUCTION = (
    "Напиши сводку проверки для преподавателя: 2–5 предложений связным текстом. "
    "Итог по требованиям, главные проблемы и что не удалось проверить. "
    "Не используй JSON, Markdown и списки; не повторяй вердикты по каждому требованию, "
    "индивидуальные вопросы и эталонные ответы."
)

logger = structlog.get_logger(__name__)


class ReviewState(TypedDict, total=False):
    request: dict[str, Any]
    survey: dict[str, Any]
    verdicts: Annotated[list[dict[str, Any]], operator.add]
    scenario_results: Annotated[list[dict[str, Any]], operator.add]
    partial_reasons: Annotated[list[str], operator.add]
    checked: list[dict[str, Any]]
    questions: list[dict[str, Any]]
    feedback: list[dict[str, Any]]
    summary: str
    result: dict[str, Any]
    status: str


class RequirementTask(TypedDict):
    requirement: dict[str, Any]
    survey: dict[str, Any]
    request: dict[str, Any]


class ScenarioTask(TypedDict):
    scenario: dict[str, Any]
    survey: dict[str, Any]
    request: dict[str, Any]


LOCATE_STEPS = 4
LOCATE_INSTRUCTION = (
    "Требование нарушено. Найди в коде студента место, которое вызывает нарушение: найди обработчик "
    "(`repo_search`) и прочитай нужные строки (`repo_read_file`). Код не меняй."
)
MIN_QUESTIONS = 3

SCENARIO_INSTRUCTION = (
    "Выполни утверждённый преподавателем сценарий проверки на этой сдаче: воспроизведи условия и шаги "
    "инструментами и сравни фактический результат с ожидаемым. passed — фактический результат совпал с "
    "ожидаемым, failed — не совпал, not_checked — шаг выполнить не удалось. Ожидаемый результат никогда не "
    "подставляй вместо фактического; в evidence_ids — только подтверждения этого запуска."
)


@dataclass(slots=True)
class ReviewDeps(GraphDeps):
    sandbox: SandboxClient | None = None
    blocked_scopes: set[str] = field(default_factory=set)
    questions_count: int = 4


def verdict_dict(verdict: RequirementVerdict) -> dict[str, Any]:
    return {
        "requirement_id": verdict.requirement_id,
        "status": verdict.status.value,
        "explanation": verdict.explanation,
        "evidence_ids": verdict.evidence_ids,
        "assumptions": verdict.assumptions,
        "tool_failure": verdict.tool_failure,
    }


def _verdict_from_dict(data: dict[str, Any]) -> RequirementVerdict:
    return RequirementVerdict(
        requirement_id=data["requirement_id"],
        status=RequirementStatus(data["status"]),
        explanation=data.get("explanation", ""),
        evidence_ids=list(data.get("evidence_ids", [])),
        assumptions=list(data.get("assumptions", [])),
        tool_failure=bool(data.get("tool_failure")),
    )


def build_review_graph(
    deps: ReviewDeps, checkpointer: BaseCheckpointSaver[Any] | None
) -> CompiledStateGraph[Any, Any, Any, Any]:
    emitter = deps.emitter
    system = SystemMessage(content=deps.prompt.text)

    def document_ref(request: dict[str, Any]) -> DocumentRef | None:
        raw = request.get("document")
        return DocumentRef.model_validate(raw) if raw else None

    # One set for the whole run: requirement checks run in parallel on the same sandbox.
    workspace_changes = WorkspaceChanges()

    async def tool_context(request: dict[str, Any]) -> ToolContext:
        ref = document_ref(request)
        document = None
        if request["submission_format"] == "file" and ref is not None:
            document = await deps.document(ref)
        return ToolContext(
            run_id=deps.run_id,
            settings=deps.tool_settings,
            sandbox=deps.sandbox if is_code_format(request["submission_format"]) else None,
            document=document,
            document_name=ref.original_name if ref else None,
            workspace_changes=workspace_changes,
        )

    def executor_for(ctx: ToolContext, request: dict[str, Any], node: str) -> ToolExecutor:
        return ToolExecutor(
            ctx=ctx,
            journal=deps.journal,
            tools=submission_toolset(request["submission_format"], agent="review"),
            emitter=emitter,
            budget=deps.budget,
            node=node,
            blocked_scopes=deps.blocked_scopes,
        )

    async def prepare(state: ReviewState) -> ReviewState:
        request = state["request"]
        tools = [t.name for t in submission_toolset(request["submission_format"], agent="review")]
        emitter.step("prepare", "finished", f"Формат {request['submission_format']}: инструменты {', '.join(tools)}")
        return {"survey": {"format": request["submission_format"], "toolset": tools}}

    async def survey(state: ReviewState) -> ReviewState:
        request = state["request"]
        result: dict[str, Any] = dict(state.get("survey", {}))
        result["evidence_ids"] = []
        if request["submission_format"] == "file":
            ref = document_ref(request)
            if ref is None:
                result["unavailable"] = "Файл сдачи не передан"
                return {"survey": result}
            try:
                ctx = await tool_context(request)
            except DocumentError as exc:
                result["unavailable"] = f"Документ недоступен: {exc}"
                emitter.step("survey", "failed", result["unavailable"])
                return {"survey": result}
            outline = await executor_for(ctx, request, "survey").execute(
                name="doc_outline", args={}, call_id="survey-outline", scope="survey"
            )
            result["document"] = outline.result
            return {"survey": result}

        if deps.sandbox is None:
            result["unavailable"] = "Песочница не передана"
            emitter.step("survey", "failed", result["unavailable"])
            return {"survey": result}
        ctx = await tool_context(request)
        executor = executor_for(ctx, request, "survey")
        listing = await executor.execute(
            name="repo_list_files", args={"path": ".", "depth": 3}, call_id="survey-files", scope="survey"
        )
        if not listing.ok:
            result["unavailable"] = listing.error or "Не удалось получить список файлов"
            return {"survey": result}
        result["files"] = [e["path"] for e in listing.result.get("entries", []) if e.get("type") != "dir"][:200]
        tests = await executor.execute(name="app_run_tests", args={}, call_id="survey-tests", scope="survey")
        if tests.ok:
            result["tests"] = {
                "passed": tests.result.get("passed"),
                "summary": tests.result.get("summary"),
                "coverage": tests.result.get("coverage"),
                "command": tests.result.get("command"),
                "evidence_ids": [str(e.id) for e in tests.evidence],
            }
        else:
            result["tests"] = {"error": tests.error, "unavailable": tests.unavailable}
        logs = await executor.execute(name="app_logs", args={"tail": 50}, call_id="survey-logs", scope="survey")
        if logs.ok:
            result["logs_evidence_ids"] = [str(e.id) for e in logs.evidence]
        result["evidence_ids"] = [str(e.id) for e in [*tests.evidence, *logs.evidence]]
        return {"survey": result}

    def fan_out(state: ReviewState) -> list[Send]:
        request = state["request"]
        compact_request = {
            k: request.get(k)
            for k in ("submission_format", "scenarios", "document", "similarity", "repo_url", "commit_sha")
        }
        sends = [
            Send(
                "check_requirement",
                RequirementTask(requirement=req, survey=state.get("survey", {}), request=compact_request),
            )
            for req in request["requirements"]
        ]
        if is_code_format(request["submission_format"]):
            sends += [
                Send(
                    "check_scenario", ScenarioTask(scenario=s, survey=state.get("survey", {}), request=compact_request)
                )
                for s in request.get("scenarios") or []
            ]
        return sends

    async def check_scenario(task: ScenarioTask) -> ReviewState:
        """Run one approved scenario: its own tool calls and its own result, shown to the teacher only."""
        scenario = task["scenario"]
        request = task["request"]
        scenario_id = str(scenario.get("id"))
        base = {"scenario_id": scenario_id, "title": str(scenario.get("title") or "")}
        if task["survey"].get("unavailable"):
            reason = f"{TOOL_FAILURE_PREFIX}: {task['survey']['unavailable']}"
            return {"scenario_results": [{**base, "status": "not_checked", "explanation": reason, "evidence_ids": []}]}
        emitter.step("check_scenario", "started", f"Сценарий проверки: {base['title'][:120]}")
        ctx = await tool_context(request)
        executor = executor_for(ctx, request, "check_scenario")
        hint = synthetic_data_hint(f"{deps.run_id}:scenario:{scenario_id}")
        payload = {
            "task": "run_scenario",
            "scenario": with_fresh_emails(scenario, hint["suffix"]),
            "survey": task["survey"],
            "synthetic_data": hint,
        }
        loop = await run_tool_loop(
            deps.model,
            executor,
            [system, context_message(payload, SCENARIO_INSTRUCTION)],
            scope=f"scenario:{scenario_id}",
            max_steps=deps.max_steps,
            usage=deps.usage,
        )
        allowed = set(loop.evidence_ids)

        def validate(out: VerdictOut) -> list[str]:
            unknown = [eid for eid in out.evidence_ids if eid not in allowed]
            return [f"evidence_ids не из этого запуска: {unknown}"] if unknown else []

        try:
            out = await invoke_structured(
                deps.model,
                VerdictOut,
                loop.messages,
                method=deps.structured_method,
                validate=validate,
                usage=deps.usage,
            )
            status, explanation = out.status, out.explanation
            evidence_ids = [e for e in out.evidence_ids if e in allowed]
        except StructuredOutputError:
            status, explanation, evidence_ids = "not_checked", "Модель не вернула результат сценария", []
        if status != "not_checked" and not evidence_ids:
            status, explanation = "not_checked", f"Нет подтверждений запуска сценария. {explanation}"
        if loop.any_unavailable and status != "not_checked" and not evidence_ids:
            status = "not_checked"
        emitter.step("check_scenario", "finished", f"Сценарий {scenario_id}: {status}")
        return {
            "scenario_results": [{**base, "status": status, "explanation": explanation, "evidence_ids": evidence_ids}]
        }

    async def locate_violation(executor: ToolExecutor, messages: list[BaseMessage], requirement_id: str) -> list[str]:
        """A violation without the place in the code is not actionable for the teacher (remark -> criterion
        -> file and lines). The model gets one bounded follow-up; file facts come from the tools only."""
        locate = await run_tool_loop(
            deps.model,
            executor,
            [*messages, HumanMessage(content=LOCATE_INSTRUCTION)],
            scope=f"req:{requirement_id}:locate",
            max_steps=LOCATE_STEPS,
            usage=deps.usage,
        )
        return _file_evidence(locate.executions, None)[:2]

    async def check_requirement(task: RequirementTask) -> ReviewState:
        requirement = task["requirement"]
        survey_data = task["survey"]
        request = task["request"]
        requirement_id = str(requirement["id"])
        if survey_data.get("unavailable"):
            verdict = RequirementVerdict(
                requirement_id,
                RequirementStatus.NOT_CHECKED,
                f"{TOOL_FAILURE_PREFIX}: {survey_data['unavailable']}",
                tool_failure=True,
            )
            return {"verdicts": [verdict_dict(verdict)]}
        emitter.step("check_requirement", "started", f"Проверка требования: {requirement['text'][:120]}")
        ctx = await tool_context(request)
        executor = executor_for(ctx, request, "check_requirement")
        payload = {
            "task": "check_requirement",
            "requirement": requirement,
            "submission_format": request["submission_format"],
            "survey": survey_data,
            "scenarios": request.get("scenarios") or [],
            "similarity": request.get("similarity"),
            "synthetic_data": synthetic_data_hint(f"{deps.run_id}:req:{requirement_id}"),
        }
        messages: list[BaseMessage] = [system, context_message(payload)]
        loop = await run_tool_loop(
            deps.model,
            executor,
            messages,
            scope=f"req:{requirement_id}",
            max_steps=deps.max_steps,
            usage=deps.usage,
        )
        allowed = set(loop.evidence_ids) | set(survey_data.get("evidence_ids", []))

        def validate(out: VerdictOut) -> list[str]:
            unknown = [eid for eid in out.evidence_ids if eid not in allowed]
            return [f"evidence_ids не из этого запуска: {unknown}"] if unknown else []

        partial: list[str] = []
        try:
            out = await invoke_structured(
                deps.model,
                VerdictOut,
                loop.messages,
                method=deps.structured_method,
                validate=validate,
                usage=deps.usage,
            )
            verdict = RequirementVerdict(
                requirement_id,
                RequirementStatus(out.status),
                out.explanation,
                [e for e in out.evidence_ids if e in allowed],
                out.assumptions,
            )
        except StructuredOutputError:
            verdict = RequirementVerdict(
                requirement_id,
                RequirementStatus.NOT_CHECKED,
                "Модель не вернула корректный результат проверки",
                list(loop.evidence_ids),
            )
            partial.append("Модель не вернула корректный результат по части требований")

        if (
            verdict.status is RequirementStatus.FAILED
            and is_code_format(request["submission_format"])
            and not _file_evidence(loop.executions, set(verdict.evidence_ids))
        ):
            located = await locate_violation(executor, loop.messages, requirement_id)
            if located:
                verdict = RequirementVerdict(
                    requirement_id,
                    verdict.status,
                    verdict.explanation,
                    [*verdict.evidence_ids, *located],
                    verdict.assumptions,
                )

        if loop.any_unavailable:
            errors = "; ".join(e.error or "" for e in loop.executions if e.unavailable)
            # With a broken tool only a verdict backed by facts of this run stands; otherwise the model may
            # have turned "the app did not answer" into a violation of the requirement.
            confirmed = verdict.status in (RequirementStatus.FAILED, RequirementStatus.PASSED) and bool(
                verdict.evidence_ids
            )
            if not confirmed:
                verdict = RequirementVerdict(
                    requirement_id,
                    RequirementStatus.NOT_CHECKED,
                    f"{TOOL_FAILURE_PREFIX}: {errors}",
                    verdict.evidence_ids,
                    verdict.assumptions,
                    tool_failure=True,
                )
        if loop.exhausted and verdict.status is RequirementStatus.NOT_CHECKED:
            partial.append("Исчерпан лимит шагов проверки по части требований")
        emitter.step("check_requirement", "finished", f"Требование {requirement_id}: {verdict.status.value}")
        return {"verdicts": [verdict_dict(verdict)], "partial_reasons": partial}

    async def verify_evidence(state: ReviewState) -> ReviewState:
        request = state["request"]
        evidence = await deps.journal.list_evidence([deps.run_id])
        valid = {str(e.id) for e in evidence}
        by_id = {v["requirement_id"]: v for v in state.get("verdicts", [])}
        checked: list[dict[str, Any]] = []
        for requirement in request["requirements"]:
            raw = by_id.get(str(requirement["id"]))
            if raw is None:
                verdict = RequirementVerdict(
                    str(requirement["id"]),
                    RequirementStatus.NOT_CHECKED,
                    f"{TOOL_FAILURE_PREFIX}: проверка требования не завершилась",
                    tool_failure=True,
                )
            else:
                verdict = enforce_evidence(_verdict_from_dict(raw), valid)
            checked.append(verdict_dict(verdict))
        emitter.step("verify_evidence", "finished", f"Подтверждения сверены: {len(valid)}")
        return {"checked": checked}

    async def cross_check(state: ReviewState) -> ReviewState:
        """Re-check `passed` and unresolved `not_checked` verdicts against secret-exposure facts of this run.

        Requirement branches run in parallel and each sees only its own tool calls: a branch for
        "do not return the password hash" may probe only a safe endpoint while another branch has
        already received the hash from POST /register. The facts come from tool results, never from
        the model; this step can only turn a verdict into `failed`, never into `passed`. A branch that
        probed wrong paths ends with `not_checked` while the leak is already on record: that is settled
        here too. A tool failure is left as is.
        """
        checked = state.get("checked", [])
        request = state["request"]
        evidence = await deps.journal.list_evidence([deps.run_id])
        facts = [
            {"id": str(e.id), "ref": e.ref, "excerpt": e.excerpt[:600]}
            for e in evidence
            if e.kind is EvidenceKind.HTTP and SECRET_FIELDS_NOTE in e.excerpt
        ]
        texts = {str(r["id"]): f"{r['text']} {r.get('check_hint') or ''}" for r in state["request"]["requirements"]}
        # Only requirements about not disclosing secrets are re-checked: given leak facts, the model tends to
        # "re-check" unrelated status-code requirements against other branches' responses and downgrade them.
        reviewable = (RequirementStatus.PASSED.value, RequirementStatus.NOT_CHECKED.value)
        passed = [
            v
            for v in checked
            if v["status"] in reviewable
            and not v.get("tool_failure")
            and is_disclosure_requirement(texts.get(v["requirement_id"], ""))
        ]
        if not facts or not passed:
            return {}
        fact_ids = {f["id"] for f in facts}
        updated: dict[str, dict[str, Any]] = {}
        for verdict in passed:
            allowed = fact_ids | set(verdict["evidence_ids"])
            payload = {
                "task": "cross_check_requirement",
                "instruction": (
                    "Перепроверь вердикт с учётом фактов всего запуска. Факты — фактические "
                    "HTTP-ответы приложения, в которых были поля с секретами. Если хотя бы один факт "
                    "нарушает требование, верни `failed` и укажи id этого факта в evidence_ids. "
                    "Если факты к требованию не относятся, верни прежний статус с прежними evidence_ids."
                ),
                "requirement": {"id": verdict["requirement_id"], "text": texts.get(verdict["requirement_id"], "")},
                "current_verdict": {"status": verdict["status"], "explanation": verdict["explanation"]},
                "run_facts": facts,
            }

            def validate(out: VerdictOut, allowed: set[str] = allowed) -> list[str]:
                unknown = [eid for eid in out.evidence_ids if eid not in allowed]
                return [f"evidence_ids не из этого запуска: {unknown}"] if unknown else []

            try:
                out = await invoke_structured(
                    deps.model,
                    VerdictOut,
                    [system, context_message(payload)],
                    method=deps.structured_method,
                    validate=validate,
                    usage=deps.usage,
                )
            except StructuredOutputError:
                continue
            if out.status != RequirementStatus.FAILED.value:
                continue
            evidence_ids = [e for e in out.evidence_ids if e in allowed]
            if is_code_format(request["submission_format"]):
                # The fact of the leak came from another branch; the place in the code is looked up here.
                ctx = await tool_context(request)
                located = await locate_violation(
                    executor_for(ctx, request, "cross_check"),
                    [
                        system,
                        context_message({**payload, "verdict": {"status": "failed", "explanation": out.explanation}}),
                    ],
                    verdict["requirement_id"],
                )
                evidence_ids += located
                allowed = allowed | set(located)
            downgraded = enforce_evidence(
                RequirementVerdict(
                    verdict["requirement_id"],
                    RequirementStatus.FAILED,
                    out.explanation,
                    evidence_ids,
                    out.assumptions,
                ),
                allowed,
            )
            updated[verdict["requirement_id"]] = verdict_dict(downgraded)
        if updated:
            emitter.step("cross_check", "finished", f"Пересмотрено по фактам запуска: {len(updated)}")
        return {"checked": [updated.get(v["requirement_id"], v) for v in checked]}

    async def questions(state: ReviewState) -> ReviewState:
        evidence = {str(e.id): e for e in await deps.journal.list_evidence([deps.run_id])}
        requirements = _requirements_view(state, evidence)
        payload = {
            "task": "individual_questions",
            "count": deps.questions_count,
            "submission_format": state["request"]["submission_format"],
            "requirements": requirements,
        }
        try:
            out = await invoke_structured(
                deps.model,
                IndividualQuestionsOut,
                [system, context_message(payload, QUESTIONS_INSTRUCTION)],
                method=deps.structured_method,
                validate=lambda o: (
                    []
                    if len(o.questions) >= min(MIN_QUESTIONS, deps.questions_count)
                    else [f"Нужно {deps.questions_count} вопросов, получено {len(o.questions)}"]
                ),
                usage=deps.usage,
            )
            items = bind_to_code([q.model_dump() for q in out.questions[: deps.questions_count + 2]], requirements)
            emitter.step("questions", "finished", f"Индивидуальных вопросов: {len(items)}")
            return {"questions": items}
        except StructuredOutputError:
            emitter.step("questions", "failed", "Индивидуальные вопросы не сформированы")
            return {"questions": [], "partial_reasons": ["Индивидуальные вопросы не сформированы"]}

    async def feedback(state: ReviewState) -> ReviewState:
        checked = state.get("checked", [])
        # Only confirmed violations become remarks: `not_checked` says nothing about the work (launch error,
        # unavailable model or tool) and must not reach the student as a problem of their solution.
        targets = [v for v in checked if v["status"] == RequirementStatus.FAILED and not v["tool_failure"]]
        if not targets:
            return {"feedback": []}
        evidence = {str(e.id): e for e in await deps.journal.list_evidence([deps.run_id])}
        target_ids = {v["requirement_id"] for v in targets}
        reference_answers = [q["reference_answer"] for q in state.get("questions", [])]
        payload = {
            "task": "student_feedback",
            "feedback_rules": state["request"].get("feedback_rules"),
            "requirements": [r for r in _requirements_view(state, evidence) if r["id"] in target_ids],
        }

        def validate(out: StudentFeedbackOut) -> list[str]:
            return feedback_violations([i.model_dump() for i in out.items], target_ids, reference_answers)

        try:
            out = await invoke_structured(
                deps.model,
                StudentFeedbackOut,
                [system, context_message(payload)],
                method=deps.structured_method,
                validate=validate,
                usage=deps.usage,
            )
            items = [i.model_dump() for i in out.items]
        except StructuredOutputError:
            items = []
        # Items that still break the rules are dropped rather than shown to the student.
        safe = [i for i in items if not feedback_violations([i], target_ids, reference_answers)]
        covered = {i["requirement_id"] for i in safe}
        for target in targets:
            if target["requirement_id"] not in covered:
                # A confirmed violation must not vanish because the model's wording was refused: the student gets
                # a plain remark naming the requirement; the place in the code comes from the check's evidence.
                safe.append(
                    fallback_remark(target["requirement_id"], _requirement_text(state, target), reference_answers)
                )
        emitter.step("feedback", "finished", f"Замечаний студенту: {len(safe)}")
        return {"feedback": safe}

    async def finalize(state: ReviewState) -> ReviewState:
        checked = state.get("checked", [])
        evidence_objects = await deps.journal.list_evidence([deps.run_id])
        evidence = {str(e.id): e for e in evidence_objects}
        failures = [v for v in checked if v["tool_failure"]]
        reasons = list(dict.fromkeys(state.get("partial_reasons", [])))
        if failures:
            reasons.insert(0, f"Не проверено из-за сбоя инструментов: {len(failures)} из {len(checked)} требований")
        partial_reason = "; ".join(reasons) or None
        payload = {
            "task": "teacher_summary",
            "requirements": _requirements_view(state, evidence),
            "tests": state.get("survey", {}).get("tests"),
            "partial_reason": partial_reason,
        }
        try:
            reply = await invoke_text(
                deps.model, [system, context_message(payload, SUMMARY_INSTRUCTION)], usage=deps.usage
            )
        except Exception:  # noqa: BLE001 - the summary is optional, the report is not
            reply = ""
        summary = _plain_summary(reply)
        if not summary:
            if reply.strip():
                logger.warning("teacher_summary_rejected", run_id=str(deps.run_id), reply_start=reply.strip()[:40])
            passed = sum(1 for v in checked if v["status"] == RequirementStatus.PASSED)
            summary = f"Выполнено {passed} из {len(checked)} требований."
            if partial_reason:
                summary += f" Отчёт частичный: {partial_reason}."
        result = build_review_result(
            verdicts=checked,
            evidence=[e.to_public() for e in evidence_objects],
            summary=summary.strip(),
            questions=state.get("questions", []),
            feedback=state.get("feedback", []),
            partial_reason=partial_reason,
            scenarios=_scenario_results(state, {str(e.id) for e in evidence_objects}),
        )
        emitter.step("finalize", "finished", "Отчёт сформирован")
        return {"result": result, "status": "partial" if partial_reason else "completed", "summary": summary}

    graph = StateGraph(ReviewState)
    graph.add_node("prepare", prepare)
    graph.add_node("survey", survey)
    # The node receives the Send payload (RequirementTask) instead of the full state.
    graph.add_node("check_requirement", check_requirement)  # type: ignore[arg-type]
    graph.add_node("check_scenario", check_scenario)  # type: ignore[arg-type]
    graph.add_node("verify_evidence", verify_evidence)
    graph.add_node("cross_check", cross_check)
    graph.add_node("questions", questions)
    graph.add_node("feedback", feedback)
    graph.add_node("finalize", finalize)
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "survey")
    graph.add_conditional_edges("survey", fan_out, ["check_requirement", "check_scenario"])
    # Two plain edges, not a join: with no approved scenarios check_scenario never runs. Send branches of
    # both nodes finish in the same superstep, so verify_evidence still runs once after all of them.
    graph.add_edge("check_requirement", "verify_evidence")
    graph.add_edge("check_scenario", "verify_evidence")
    graph.add_edge("verify_evidence", "cross_check")
    graph.add_edge("cross_check", "questions")
    graph.add_edge("questions", "feedback")
    graph.add_edge("feedback", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile(checkpointer=checkpointer)


def _file_evidence(executions: list[Any], only: set[str] | None) -> list[str]:
    """Ids of code evidence (file and lines), read ranges first; ``only`` limits them to the cited ones."""
    found = [
        (e.name != "repo_read_file", str(ev.id))
        for e in executions
        for ev in e.evidence
        if ev.kind is EvidenceKind.FILE and (only is None or str(ev.id) in only)
    ]
    return [eid for _, eid in sorted(found, key=lambda x: x[0])]


def synthetic_data_hint(scope: str) -> dict[str, str]:
    """Checks run in parallel against one app, and a rerun meets the data of earlier runs in the same running
    app: each branch of each run creates its own users, or a "new" email is already taken and 201 turns into 409.
    The scope must include the run id."""
    tag = hashlib.sha256(scope.encode()).hexdigest()[:8]
    return {
        "suffix": tag,
        "rule": f"Создаваемые данные делай уникальными для этой проверки: email вида user-{tag}-1@example.test, "
        f"user-{tag}-2@example.test; другие проверки идут параллельно в том же приложении.",
    }


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def with_fresh_emails(scenario: dict[str, Any], tag: str) -> dict[str, Any]:
    """An approved scenario keeps the email it was recorded with, but that address may already exist in the app
    (the requirement checks of the same run register users too), and a "new" email then answers 409 instead of
    201. Each distinct address becomes a fresh one for this run, the same one in every step, so "the same email"
    in a later step still refers to it."""
    mapping: dict[str, str] = {}

    def fresh(match: re.Match[str]) -> str:
        return mapping.setdefault(match.group(0).lower(), f"user-{tag}-s{len(mapping) + 1}@example.test")

    def rewrite(value: Any) -> Any:
        if isinstance(value, str):
            return _EMAIL.sub(fresh, value)
        if isinstance(value, list):
            return [rewrite(v) for v in value]
        return value

    return {k: rewrite(v) if k in ("conditions", "steps", "expected") else v for k, v in scenario.items()}


_SECRET_WORDS = re.compile(
    r"парол|password|хеш|hash|токен|token|секрет|secret|ключ|key|credential|учётн|учетн|персональн",
    re.IGNORECASE,
)


def is_disclosure_requirement(text: str) -> bool:
    """A requirement about secrets in responses: the only kind that run-wide leak facts can break."""
    return bool(_SECRET_WORDS.search(text))


def _scenario_results(state: ReviewState, valid_evidence: set[str]) -> list[dict[str, Any]]:
    """One result per approved scenario, in the request order; missing branches are not_checked."""
    by_id = {r["scenario_id"]: r for r in state.get("scenario_results", [])}
    request = state["request"]
    if not is_code_format(request["submission_format"]):
        return []
    results = []
    for scenario in request.get("scenarios") or []:
        sid = str(scenario.get("id"))
        raw = by_id.get(sid) or {
            "scenario_id": sid,
            "title": str(scenario.get("title") or ""),
            "status": "not_checked",
            "explanation": f"{TOOL_FAILURE_PREFIX}: сценарий не выполнился",
            "evidence_ids": [],
        }
        evidence_ids = [e for e in raw["evidence_ids"] if e in valid_evidence]
        if raw["status"] != "not_checked" and not evidence_ids:
            # A scenario result is a fact of a run: without its evidence (e.g. dropped from the report) neither
            # "passed" nor "failed" stands, the title alone never counts as a success.
            raw = {
                **raw,
                "status": "not_checked",
                "explanation": f"Нет подтверждений запуска сценария. {raw.get('explanation') or ''}".strip(),
            }
        results.append({**raw, "evidence_ids": evidence_ids})
    return results


def _plain_summary(reply: str) -> str:
    """Keep the summary only if it is prose.

    Given a JSON context, the model may answer with JSON (verdicts, questions and reference
    answers) instead of a summary. Such a reply is not shown to the teacher as text.
    """
    text = reply.strip()
    return "" if text.startswith(("{", "[", "```")) else text


def _requirement_text(state: ReviewState, verdict: dict[str, Any]) -> str:
    wanted = str(verdict["requirement_id"])
    return next((r["text"] for r in state["request"]["requirements"] if str(r["id"]) == wanted), "")


def fallback_remark(requirement_id: str, text: str, reference_answers: list[str]) -> dict[str, str]:
    """A remark without the model's wording: the requirement and what to do, never code or a reference answer."""
    named = f"Работа не выполняет требование «{text.strip().rstrip('.')}». " if text.strip() else ""
    item = {"requirement_id": requirement_id, "text": f"{named}Найдите место по ссылке на код и исправьте его."}
    if feedback_violations([item], {requirement_id}, reference_answers):
        item["text"] = "Работа не выполняет одно из требований задания. Найдите место по ссылке на код и исправьте его."
    return item


def _requirements_view(state: ReviewState, evidence: dict[str, Any]) -> list[dict[str, Any]]:
    by_id = {v["requirement_id"]: v for v in state.get("checked", [])}
    view = []
    for requirement in state["request"]["requirements"]:
        verdict = by_id.get(str(requirement["id"]), {})
        view.append(
            {
                "id": str(requirement["id"]),
                "text": requirement["text"],
                "status": verdict.get("status"),
                "explanation": verdict.get("explanation"),
                "evidence": [
                    {
                        "id": eid,
                        "kind": evidence[eid].kind.value,
                        "ref": evidence[eid].ref,
                        "excerpt": evidence[eid].excerpt[:300],
                    }
                    for eid in verdict.get("evidence_ids", [])
                    if eid in evidence
                ],
            }
        )
    return view
