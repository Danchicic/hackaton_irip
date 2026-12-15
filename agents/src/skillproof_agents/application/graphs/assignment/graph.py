"""AssignmentAgent graph: load_context -> respond -> validate -> (repair) -> emit."""

import json
import operator
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore

from skillproof_agents.application.documents.models import OutlineSection
from skillproof_agents.application.dto import AssignmentDraft, DocumentRef
from skillproof_agents.application.graphs.assignment.schemas import AssignmentProposal
from skillproof_agents.application.graphs.assignment.validation import (
    ValidationContext,
    cited_preference_refs,
    cited_rule_ids,
    normalize_proposal,
    validate_proposal,
)
from skillproof_agents.application.graphs.common.deps import GraphDeps
from skillproof_agents.application.graphs.common.llm import (
    StructuredOutputError,
    context_message,
    invoke_structured,
    run_tool_loop,
)
from skillproof_agents.application.graphs.common.text import emit_text
from skillproof_agents.application.graphs.profile.store import ProfileStore
from skillproof_agents.application.interfaces.documents import DocumentError
from skillproof_agents.application.runs.errors import AgentRunError
from skillproof_agents.application.tools.base import MemorySearchFn, ToolContext
from skillproof_agents.application.tools.executor import ToolExecutor
from skillproof_agents.application.tools.registry import assignment_toolset
from skillproof_agents.domain.profile import parse_preference_ref, preference_ref

MAX_ATTEMPTS = 2
HISTORY_TURNS = 12


class AssignmentState(TypedDict, total=False):
    request: dict[str, Any]
    history: Annotated[list[dict[str, str]], operator.add]
    outline: list[dict[str, Any]]
    memory_rules: list[dict[str, Any]]
    # Explicit rules already turned into requirements in this chat: they are not proposed again, so a
    # requirement the teacher deleted from the draft does not come back on the next message.
    handled_rule_ids: Annotated[list[str], operator.add]
    # Active profile preferences loaded for this turn (empty when the profile switch is off).
    preferences: list[dict[str, Any]]
    # Preferences already applied in this chat: not offered again, so a point the teacher removed stays removed.
    handled_preference_ids: Annotated[list[str], operator.add]
    notes: list[str]
    scratch: list[BaseMessage]
    proposal: dict[str, Any] | None
    errors: list[str]
    attempts: int
    reply: str
    draft_event: dict[str, Any] | None


@dataclass(slots=True)
class AssignmentDeps(GraphDeps):
    list_memory: Callable[[], Awaitable[list[dict[str, Any]]]] | None = None
    search_memory: MemorySearchFn | None = None


def _section_label(section: dict[str, Any]) -> str:
    pages = (section.get("page_start"), section.get("page_end"))
    where = ""
    if pages[0]:
        where = f", стр. {pages[0]}" if pages[0] == pages[1] or not pages[1] else f", стр. {pages[0]}–{pages[1]}"
    return f"Методичка: {section.get('title') or section['id']}{where}"


def _rules_to_cover(state: AssignmentState) -> set[str]:
    request = state["request"]
    if request["mode"] != "message" or not request.get("use_memory"):
        return set()
    draft = AssignmentDraft.model_validate(request.get("draft") or {})
    in_draft = {s.ref for r in draft.requirements for s in r.sources if s.kind == "memory" and s.ref}
    rules = {r["rule_id"] for r in state.get("memory_rules", [])}
    return rules - in_draft - set(state.get("handled_rule_ids", []))


def _offered_preferences(state: AssignmentState) -> list[dict[str, Any]]:
    """Preferences the model may apply in this turn: loaded now, not yet applied in this draft or chat."""
    request = state["request"]
    if request["mode"] != "message" or not request.get("use_memory"):
        return []
    draft = AssignmentDraft.model_validate(request.get("draft") or {})
    in_draft = {
        parsed[0]
        for r in draft.requirements
        for s in r.sources
        if s.kind == "profile" and (parsed := parse_preference_ref(s.ref)) is not None
    }
    handled = set(state.get("handled_preference_ids", [])) | in_draft
    return [p for p in state.get("preferences", []) if p["id"] not in handled]


def _validation_context(state: AssignmentState) -> ValidationContext:
    request = state["request"]
    return ValidationContext(
        mode=request["mode"],
        draft=AssignmentDraft.model_validate(request.get("draft") or {}),
        teacher_text=request.get("text") or "",
        message_ref=request["message_ref"],
        methodology_enabled=bool(request.get("use_methodology") and state.get("outline")),
        memory_enabled=bool(request.get("use_memory")),
        outline_ids={s["id"] for s in state.get("outline", [])},
        outline_labels={s["id"]: _section_label(s) for s in state.get("outline", [])},
        memory_rule_ids={r["rule_id"] for r in state.get("memory_rules", [])},
        memory_rule_texts={r["rule_id"]: r["text"] for r in state.get("memory_rules", [])},
        rules_to_cover=_rules_to_cover(state),
        preferences={p["ref"]: (p["statement"], p["confirmed_in"]) for p in _offered_preferences(state)},
        question_kind=request.get("kind"),
        question_count=request.get("count"),
    )


def _draft_payload(proposal: AssignmentProposal) -> dict[str, Any] | None:
    if not (proposal.requirement_ops or proposal.questions or proposal.conflicts):
        return None
    ops: list[dict[str, Any]] = []
    new_index = 0
    for op in proposal.requirement_ops:
        item = op.model_dump(exclude_none=True)
        if op.op == "add":
            new_index += 1
            item["temp_id"] = f"new-{new_index}"
        ops.append(item)
    return {
        "kind": "assignment",
        "requirement_ops": ops,
        "questions": [q.model_dump() for q in proposal.questions],
        "conflicts": [c.model_dump() for c in proposal.conflicts],
    }


def build_assignment_graph(
    deps: AssignmentDeps, checkpointer: BaseCheckpointSaver[Any] | None, store: BaseStore | None = None
) -> CompiledStateGraph[Any, Any, Any, Any]:
    emitter = deps.emitter

    def methodology_ref(state: AssignmentState) -> DocumentRef | None:
        request = state["request"]
        raw = request.get("methodology")
        if not request.get("use_methodology") or not raw:
            return None
        return DocumentRef.model_validate(raw)

    async def load_context(state: AssignmentState, runtime: Runtime[None]) -> AssignmentState:
        request = state["request"]
        outline: list[dict[str, Any]] = []
        notes: list[str] = []
        ref = methodology_ref(state)
        if ref is not None:
            emitter.step("load_context", "started", "Чтение методички")
            try:
                document = await deps.document(ref)
                outline = [s.to_dict() for s in document.outline] or [
                    {"id": "p1", "title": "Весь документ", "level": 1, "page_start": 1, "page_end": document.page_count}
                ]
                emitter.step("load_context", "finished", f"Методичка: {document.page_count} стр.")
            except DocumentError as exc:
                notes.append(f"Методичка недоступна: {exc}")
                emitter.step("load_context", "failed", f"Методичка недоступна: {exc}")
        rules: list[dict[str, Any]] = []
        if request.get("use_memory") and deps.list_memory is not None:
            rules = await deps.list_memory()
            emitter.step("load_context", "finished", f"Правила дисциплины из памяти: {len(rules)}")
        preferences: list[dict[str, Any]] = []
        teacher_id, discipline_id = request.get("teacher_id"), request.get("discipline_id")
        # Only active preferences of this teacher: general ones and those of this discipline. The switch off
        # means no read at all, and an earlier checkpoint cannot leak them: the field is overwritten every turn.
        if request.get("use_memory") and runtime.store is not None and teacher_id and discipline_id:
            profile = ProfileStore(runtime.store)
            for preference in await profile.applicable(teacher_id, discipline_id):
                preferences.append(
                    {
                        "id": preference.id,
                        "ref": preference_ref(preference),
                        "scope": preference.scope.value,
                        "statement": preference.statement,
                        "applies_when": preference.applies_when,
                        "action": preference.action,
                        "confirmed_in": preference.independent_assignments,
                    }
                )
            emitter.step("load_context", "finished", f"Предпочтения из профиля: {len(preferences)}")
        return {
            "outline": outline,
            "memory_rules": rules,
            "preferences": preferences,
            "notes": notes,
            "attempts": 0,
            "errors": [],
            "proposal": None,
        }

    async def respond(state: AssignmentState) -> AssignmentState:
        request = state["request"]
        emitter.step("respond", "started", "Подготовка ответа")
        ref = methodology_ref(state)
        document = await deps.document(ref) if ref is not None and state.get("outline") else None
        if document is not None and not document.outline:
            # Synthetic single section so that sources can point at it.
            document.outline = [OutlineSection("p1", "Весь документ", 1, 1, document.page_count)]
        use_memory = bool(request.get("use_memory"))
        ctx = ToolContext(
            run_id=deps.run_id,
            settings=deps.tool_settings,
            document=document,
            document_name=ref.original_name if ref else None,
            memory_search=deps.search_memory if use_memory else None,
        )
        executor = ToolExecutor(
            ctx=ctx,
            journal=deps.journal,
            tools=assignment_toolset(methodology=document is not None, memory=use_memory),
            emitter=emitter,
            budget=deps.budget,
            node="respond",
        )
        draft = AssignmentDraft.model_validate(request.get("draft") or {})
        payload = {
            "task": "assignment_questions" if request["mode"] == "questions" else "assignment_message",
            "teacher_message": request.get("text") or "",
            "message_ref": request["message_ref"],
            "submission_format": request.get("submission_format"),
            "sources": {"methodology": document is not None, "memory": use_memory},
            "methodology": {"name": ctx.document_name, "outline": state.get("outline", [])}
            if document is not None
            else None,
            "memory_rules": state.get("memory_rules", []),
            # Saved discipline rules not yet reflected in the draft: each must become a requirement (or be
            # merged into a matching one as an extra source) unless it does not apply to this assignment.
            "memory_rules_to_cover": sorted(_rules_to_cover(state)),
            # Inferred working preferences of this teacher, each confirmed in at least two assignments.
            "teacher_preferences": [
                {k: p[k] for k in ("ref", "statement", "applies_when", "action")} for p in _offered_preferences(state)
            ],
            "draft": {
                "requirements": [
                    {
                        "id": r.id,
                        "position": i + 1,
                        "text": r.text,
                        "check_hint": r.check_hint,
                        "sources": [s.model_dump(exclude_none=True) for s in r.sources],
                        "manual": r.is_manual,
                    }
                    for i, r in enumerate(draft.requirements)
                ],
                "questions": [q.model_dump(exclude={"reference_answer"}) for q in draft.questions],
            },
            "questions_request": {"kind": request.get("kind"), "count": request.get("count")}
            if request["mode"] == "questions"
            else None,
            "notes": state.get("notes", []),
        }
        history: list[BaseMessage] = []
        for turn in state.get("history", [])[-HISTORY_TURNS:]:
            cls = HumanMessage if turn["role"] == "teacher" else AIMessage
            history.append(cls(content=turn["text"]))
        messages: list[BaseMessage] = [
            SystemMessage(content=deps.prompt.text),
            *history,
            context_message(payload, request.get("text") or None),
        ]
        loop = await run_tool_loop(
            deps.model, executor, messages, scope="assignment", max_steps=deps.max_steps, usage=deps.usage
        )
        scratch = list(loop.messages)
        try:
            proposal = await invoke_structured(
                deps.model,
                AssignmentProposal,
                scratch,
                method=deps.structured_method,
                retries=0,
                usage=deps.usage,
            )
            return {"scratch": scratch, "proposal": proposal.model_dump(), "errors": [], "attempts": 1}
        except StructuredOutputError as exc:
            return {"scratch": scratch, "proposal": None, "errors": exc.errors, "attempts": 1}

    async def validate(state: AssignmentState) -> AssignmentState:
        raw = state.get("proposal")
        if raw is None:
            return {"errors": state.get("errors") or ["Пустой ответ модели"]}
        ctx = _validation_context(state)
        proposal = normalize_proposal(AssignmentProposal.model_validate(raw), ctx)
        errors = validate_proposal(proposal, ctx)
        if errors:
            emitter.step("validate", "failed", "Черновик не прошёл проверку структуры")
        else:
            emitter.step("validate", "finished", "Черновик прошёл проверку структуры")
        return {"proposal": proposal.model_dump(), "errors": errors}

    def after_validate(state: AssignmentState) -> Literal["emit", "repair", "fail"]:
        if not state.get("errors"):
            return "emit"
        return "repair" if state.get("attempts", 0) < MAX_ATTEMPTS else "fail"

    async def repair(state: AssignmentState) -> AssignmentState:
        emitter.step("repair", "started", "Исправление черновика по ошибкам проверки")
        errors = state.get("errors", [])
        rejected = state.get("proposal")
        # Without its own rejected answer the model regenerates from scratch and repeats the same
        # omission (seen with deepseek-v4-flash: sources missing twice); show what to fix.
        previous: list[BaseMessage] = (
            [AIMessage(content="Мой предыдущий ответ:\n" + json.dumps(rejected, ensure_ascii=False)[:8000])]
            if rejected
            else []
        )
        messages = [
            *state.get("scratch", []),
            *previous,
            HumanMessage(
                content="Предыдущий ответ не прошёл проверку. Исправь ошибки и верни объект заново:\n- "
                + "\n- ".join(errors)
            ),
        ]
        attempts = state.get("attempts", 0) + 1
        try:
            proposal = await invoke_structured(
                deps.model,
                AssignmentProposal,
                messages,
                method=deps.structured_method,
                retries=0,
                usage=deps.usage,
            )
            return {"proposal": proposal.model_dump(), "attempts": attempts}
        except StructuredOutputError as exc:
            return {"proposal": None, "errors": exc.errors, "attempts": attempts}

    async def fail(state: AssignmentState) -> AssignmentState:
        raise AgentRunError(
            "assignment.invalid_proposal",
            "Модель не вернула корректный черновик: " + "; ".join(state.get("errors", []))[:1000],
        )

    async def emit(state: AssignmentState) -> AssignmentState:
        proposal = AssignmentProposal.model_validate(state["proposal"])
        draft = _draft_payload(proposal)
        if draft is not None:
            emitter.draft(draft)
        emit_text(emitter, proposal.message)
        request = state["request"]
        return {
            "reply": proposal.message,
            "draft_event": draft,
            "handled_rule_ids": sorted(cited_rule_ids(proposal)),
            "handled_preference_ids": sorted(
                parsed[0] for ref in cited_preference_refs(proposal) if (parsed := parse_preference_ref(ref))
            ),
            "scratch": [],
            "history": [
                {"role": "teacher", "text": request.get("text") or f"Сгенерировать вопросы ({request.get('kind')})"},
                {"role": "assistant", "text": proposal.message},
            ],
        }

    graph = StateGraph(AssignmentState)
    graph.add_node("load_context", load_context)
    graph.add_node("respond", respond)
    graph.add_node("validate", validate)
    graph.add_node("repair", repair)
    graph.add_node("fail", fail)
    graph.add_node("emit", emit)
    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "respond")
    graph.add_edge("respond", "validate")
    graph.add_conditional_edges("validate", after_validate, ["emit", "repair", "fail"])
    graph.add_edge("repair", "validate")
    graph.add_edge("emit", END)
    graph.add_edge("fail", END)
    return graph.compile(checkpointer=checkpointer, store=store)
