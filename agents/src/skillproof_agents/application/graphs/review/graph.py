"""ReviewAgent graph.

prepare -> survey -> check_requirement (parallel via Send) -> verify_evidence -> questions
-> feedback -> finalize
"""

import operator
from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

import structlog
from langchain_core.messages import BaseMessage, SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Send

from skillproof_agents.application.dto import DocumentRef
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
            sandbox=deps.sandbox if request["submission_format"] == "github" else None,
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
        return [
            Send(
                "check_requirement",
                RequirementTask(requirement=req, survey=state.get("survey", {}), request=compact_request),
            )
            for req in request["requirements"]
        ]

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

        if loop.any_unavailable:
            errors = "; ".join(e.error or "" for e in loop.executions if e.unavailable)
            confirmed = verdict.status is RequirementStatus.FAILED or (
                verdict.status is RequirementStatus.PASSED and verdict.evidence_ids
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
        """Re-check `passed` verdicts against secret-exposure facts gathered anywhere in this run.

        Requirement branches run in parallel and each sees only its own tool calls: a branch for
        "do not return the password hash" may probe only a safe endpoint while another branch has
        already received the hash from POST /register. The facts come from tool results, never from
        the model; this step can only downgrade a verdict, not upgrade it.
        """
        checked = state.get("checked", [])
        evidence = await deps.journal.list_evidence([deps.run_id])
        facts = [
            {"id": str(e.id), "ref": e.ref, "excerpt": e.excerpt[:600]}
            for e in evidence
            if e.kind is EvidenceKind.HTTP and SECRET_FIELDS_NOTE in e.excerpt
        ]
        passed = [v for v in checked if v["status"] == RequirementStatus.PASSED]
        if not facts or not passed:
            return {}
        texts = {str(r["id"]): r["text"] for r in state["request"]["requirements"]}
        fact_ids = {f["id"] for f in facts}
        updated: dict[str, dict[str, Any]] = {}
        for verdict in passed:
            allowed = fact_ids | set(verdict["evidence_ids"])
            payload = {
                "task": "cross_check_requirement",
                "instruction": (
                    "Перепроверь вердикт `passed` с учётом фактов всего запуска. Факты — фактические "
                    "HTTP-ответы приложения, в которых были поля с секретами. Если хотя бы один факт "
                    "нарушает требование, верни `failed` и укажи id этого факта в evidence_ids. "
                    "Если факты к требованию не относятся, верни `passed` с прежними evidence_ids."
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
            downgraded = enforce_evidence(
                RequirementVerdict(
                    verdict["requirement_id"],
                    RequirementStatus.FAILED,
                    out.explanation,
                    [e for e in out.evidence_ids if e in allowed],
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
        payload = {
            "task": "individual_questions",
            "count": deps.questions_count,
            "submission_format": state["request"]["submission_format"],
            "requirements": _requirements_view(state, evidence),
        }
        try:
            out = await invoke_structured(
                deps.model,
                IndividualQuestionsOut,
                [system, context_message(payload)],
                method=deps.structured_method,
                validate=lambda o: [] if o.questions else ["Нужен хотя бы один вопрос"],
                usage=deps.usage,
            )
            items = [q.model_dump() for q in out.questions[: deps.questions_count + 2]]
            emitter.step("questions", "finished", f"Индивидуальных вопросов: {len(items)}")
            return {"questions": items}
        except StructuredOutputError:
            emitter.step("questions", "failed", "Индивидуальные вопросы не сформированы")
            return {"questions": [], "partial_reasons": ["Индивидуальные вопросы не сформированы"]}

    async def feedback(state: ReviewState) -> ReviewState:
        checked = state.get("checked", [])
        targets = [v for v in checked if v["status"] != RequirementStatus.PASSED and not v["tool_failure"]]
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
        )
        emitter.step("finalize", "finished", "Отчёт сформирован")
        return {"result": result, "status": "partial" if partial_reason else "completed", "summary": summary}

    graph = StateGraph(ReviewState)
    graph.add_node("prepare", prepare)
    graph.add_node("survey", survey)
    # The node receives the Send payload (RequirementTask) instead of the full state.
    graph.add_node("check_requirement", check_requirement)  # type: ignore[arg-type]
    graph.add_node("verify_evidence", verify_evidence)
    graph.add_node("cross_check", cross_check)
    graph.add_node("questions", questions)
    graph.add_node("feedback", feedback)
    graph.add_node("finalize", finalize)
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "survey")
    graph.add_conditional_edges("survey", fan_out, ["check_requirement"])
    graph.add_edge("check_requirement", "verify_evidence")
    graph.add_edge("verify_evidence", "cross_check")
    graph.add_edge("cross_check", "questions")
    graph.add_edge("questions", "feedback")
    graph.add_edge("feedback", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile(checkpointer=checkpointer)


def _plain_summary(reply: str) -> str:
    """Keep the summary only if it is prose.

    Given a JSON context, the model may answer with JSON (verdicts, questions and reference
    answers) instead of a summary. Such a reply is not shown to the teacher as text.
    """
    text = reply.strip()
    return "" if text.startswith(("{", "[", "```")) else text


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
