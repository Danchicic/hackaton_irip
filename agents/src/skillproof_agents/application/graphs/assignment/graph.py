"""AssignmentAgent graph: load_context -> select_preferences -> respond -> validate -> (repair) -> emit."""

import json
import operator
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, TypedDict

import structlog
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.store.base import BaseStore

from skillproof_agents.application.documents.models import OutlineSection
from skillproof_agents.application.dto import AssignmentDraft, DocumentRef
from skillproof_agents.application.graphs.assignment.schemas import AssignmentProposal, PreferenceSelectionOut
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
from skillproof_agents.application.graphs.profile.feedback import Decision, apply_chat_feedback
from skillproof_agents.application.graphs.profile.store import ProfileStore
from skillproof_agents.application.interfaces.documents import DocumentError
from skillproof_agents.application.interfaces.locks import ProfileLock
from skillproof_agents.application.runs.errors import AgentRunError
from skillproof_agents.application.tools.base import MemorySearchFn, ToolContext
from skillproof_agents.application.tools.executor import ToolExecutor
from skillproof_agents.application.tools.registry import assignment_toolset
from skillproof_agents.domain.profile import parse_preference_ref, preference_ref

MAX_ATTEMPTS = 2
HISTORY_TURNS = 12
METHODOLOGY_EXCERPT = 6000
CAPTION_SEPARATOR = " Здесь: "
logger = structlog.get_logger(__name__)

SELECTION_TASK = (
    "Отбери предпочтения из teacher_preferences, уместные в этом задании. Предпочтение подходит, только если "
    "выполняется его applies_when, в задании (методичка, черновик или сообщение) есть подходящая операция и способ "
    "проверки. Если задание только читает данные и ничего не изменяет, предпочтение о сохранности состояния после "
    "отказа в записи не подходит. Ничего не выдумывай: operation и check_means бери из материалов задания."
)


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
    # A teacher's refusal in this chat ("только здесь", "больше не предлагай", unclear scope) also lands here.
    handled_preference_ids: Annotated[list[str], operator.add]
    # Loaded preferences that fit this assignment (topic, operation, means of checking): ref, operation, check_means.
    selected_preferences: list[dict[str, Any]]
    # Preferences suspended by an unclear refusal in this chat, waiting for the teacher's answer.
    disputed_preference_ids: list[str]
    disputed_preferences: list[dict[str, Any]]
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
    # Serialises the teacher's refusal with the background profile update (same lock as the update graph).
    profile_lock: ProfileLock | None = None
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))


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


def _used_preference_ids(state: AssignmentState) -> set[str]:
    """Applied in this draft, applied earlier in this chat or refused by the teacher in this chat."""
    draft = AssignmentDraft.model_validate(state["request"].get("draft") or {})
    in_draft = {
        parsed[0]
        for r in draft.requirements
        for s in r.sources
        if s.kind == "profile" and (parsed := parse_preference_ref(s.ref)) is not None
    }
    return set(state.get("handled_preference_ids", [])) | in_draft


def _candidate_preferences(state: AssignmentState) -> list[dict[str, Any]]:
    """Loaded now and not yet used in this draft or chat: what the relevance check looks at."""
    request = state["request"]
    if request["mode"] != "message" or not request.get("use_memory"):
        return []
    used = _used_preference_ids(state)
    return [p for p in state.get("preferences", []) if p["id"] not in used]


def _offered_preferences(state: AssignmentState) -> list[dict[str, Any]]:
    """Preferences the model may apply in this turn: candidates that fit this assignment."""
    selected = {p["ref"]: p for p in state.get("selected_preferences", [])}
    return [
        {**p, "operation": selected[p["ref"]].get("operation"), "check_means": selected[p["ref"]].get("check_means")}
        for p in _candidate_preferences(state)
        if p["ref"] in selected
    ]


def _feedback_refs(state: AssignmentState) -> dict[str, str]:
    """Preferences the teacher may refuse or clarify in this turn: loaded ones and those disputed in this chat."""
    request = state["request"]
    if request["mode"] != "message" or not request.get("use_memory"):
        return {}
    items = [*state.get("preferences", []), *state.get("disputed_preferences", [])]
    return {p["ref"]: p["id"] for p in items}


def _caption_refresh_ops(draft: AssignmentDraft, touched: set[str]) -> list[dict[str, Any]]:
    """After a teacher's manual edit the model's "Здесь: …" note may describe the old wording: drop it.

    The profile source and the preference version stay; only the explanation of how it was applied goes.
    """
    ops: list[dict[str, Any]] = []
    for requirement in draft.requirements:
        if requirement.updated_by != "teacher" or requirement.id in touched:
            continue
        stale = [s for s in requirement.sources if s.kind == "profile" and CAPTION_SEPARATOR in (s.label or "")]
        if not stale:
            continue
        sources = []
        for source in requirement.sources:
            item = source.model_dump(exclude_none=True)
            if source in stale:
                item["label"] = (source.label or "").split(CAPTION_SEPARATOR, 1)[0]
            sources.append(item)
        op: dict[str, Any] = {
            "op": "update",
            "requirement_id": requirement.id,
            "text": requirement.text,
            "sources": sources,
            "reason": "Пояснение вклада профиля устарело после ручной правки",
        }
        if requirement.check_hint is not None:
            op["check_hint"] = requirement.check_hint
        ops.append(op)
    return ops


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
        applicable_preferences={
            p["ref"] for p in _offered_preferences(state) if (p.get("operation") or "").strip() and p.get("check_means")
        },
        feedback_refs=_feedback_refs(state),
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
        disputed: list[dict[str, Any]] = []
        teacher_id, discipline_id = request.get("teacher_id"), request.get("discipline_id")
        # Only active preferences of this teacher: general ones and those of this discipline. The switch off
        # means no read at all, and an earlier checkpoint cannot leak them: the fields are overwritten every turn.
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
                        "requires_state_change": preference.requires_state_change,
                    }
                )
            visible = {p.id for p in await profile.visible(teacher_id, discipline_id)}
            for preference_id in state.get("disputed_preference_ids", []):
                stored = await profile.get(teacher_id, preference_id) if preference_id in visible else None
                if stored is not None and stored.is_disputed:
                    disputed.append({"id": stored.id, "ref": preference_ref(stored), "statement": stored.statement})
            emitter.step("load_context", "finished", f"Предпочтения из профиля: {len(preferences)}")
        return {
            "outline": outline,
            "memory_rules": rules,
            "preferences": preferences,
            "disputed_preferences": disputed,
            "selected_preferences": [],
            "notes": notes,
            "attempts": 0,
            "errors": [],
            "proposal": None,
        }

    async def select_preferences(state: AssignmentState) -> AssignmentState:
        """Before generation: keep only preferences that fit the topic, operations and means of checking."""
        candidates = _candidate_preferences(state)
        if not candidates:
            return {"selected_preferences": []}
        request = state["request"]
        draft = AssignmentDraft.model_validate(request.get("draft") or {})
        ref = methodology_ref(state)
        excerpt = None
        if ref is not None and state.get("outline"):
            excerpt = (await deps.document(ref)).text[:METHODOLOGY_EXCERPT]
        payload = {
            "task": "select_preferences",
            "instruction": SELECTION_TASK,
            "teacher_message": request.get("text") or "",
            "draft": [{"text": r.text, "check_hint": r.check_hint} for r in draft.requirements],
            "methodology": {"outline": [s["title"] for s in state.get("outline", [])], "excerpt": excerpt}
            if excerpt is not None
            else None,
            "teacher_preferences": [
                {k: p[k] for k in ("ref", "statement", "applies_when", "action", "requires_state_change")}
                for p in candidates
            ],
        }
        expected = {p["ref"] for p in candidates}

        def every_preference_judged(out: PreferenceSelectionOut) -> list[str]:
            missing = sorted(expected - {i.ref for i in out.items})
            return [f"items: оцени каждое предпочтение из teacher_preferences, нет {ref}" for ref in missing]

        try:
            selection = await invoke_structured(
                deps.model,
                PreferenceSelectionOut,
                [SystemMessage(content=deps.prompt.text), context_message(payload)],
                method=deps.structured_method,
                validate=every_preference_judged,
                retries=2,
                usage=deps.usage,
            )
        except StructuredOutputError:
            # Without a verified relevance check no preference is offered: the turn itself goes on.
            emitter.step("select_preferences", "failed", "Не удалось отобрать предпочтения профиля")
            return {"selected_preferences": []}
        by_ref = {p["ref"]: p for p in candidates}
        logger.info(
            "preferences_selected",
            changes_state=selection.changes_state,
            items=[
                {
                    "ref": i.ref,
                    "applies": i.applies,
                    "operation": bool((i.operation or "").strip()),
                    "operation_changes_state": i.operation_changes_state,
                }
                for i in selection.items
            ],
        )
        selected: list[dict[str, Any]] = []
        for item in selection.items:
            preference = by_ref.get(item.ref)
            if preference is None or not item.applies or not (item.operation or "").strip():
                continue
            writes = item.operation_changes_state or selection.changes_state
            if (preference["requires_state_change"] or item.requires_state_change) and not writes:
                continue  # A read-only assignment: nothing to compare after a refused write.
            selected.append(
                {"ref": item.ref, "operation": item.operation, "check_means": (item.check_means or "").strip() or None}
            )
        emitter.step("select_preferences", "finished", f"Подходят к заданию: {len(selected)} из {len(candidates)}")
        return {"selected_preferences": selected}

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
        used = _used_preference_ids(state)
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
            # Inferred working preferences of this teacher, each confirmed in at least two assignments, that fit
            # this assignment: the operation they apply to and how it can be checked (null: ask the teacher).
            "teacher_preferences": [
                {k: p[k] for k in ("ref", "statement", "applies_when", "action", "operation", "check_means")}
                for p in _offered_preferences(state)
            ],
            # Preferences already applied in this draft or chat and those waiting for the teacher's answer about
            # the scope of a refusal: the teacher may refuse or clarify them (preference_feedback).
            "applied_preferences": [
                {"ref": p["ref"], "statement": p["statement"]}
                for p in (state.get("preferences", []) if use_memory else [])
                if p["id"] in used
            ],
            "disputed_preferences": [
                {"ref": p["ref"], "statement": p["statement"]}
                for p in (state.get("disputed_preferences", []) if use_memory else [])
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

    async def emit(state: AssignmentState, runtime: Runtime[None]) -> AssignmentState:
        proposal = AssignmentProposal.model_validate(state["proposal"])
        request = state["request"]
        draft = _draft_payload(proposal)
        if request["mode"] == "message":
            touched = {op.requirement_id or "" for op in proposal.requirement_ops if op.op != "add"}
            refresh = _caption_refresh_ops(AssignmentDraft.model_validate(request.get("draft") or {}), touched)
            if refresh:
                draft = draft or {"kind": "assignment", "requirement_ops": [], "questions": [], "conflicts": []}
                draft["requirement_ops"].extend(refresh)
        refs = _feedback_refs(state)
        decisions: dict[str, Decision] = {
            refs[f.ref]: f.decision for f in proposal.preference_feedback if f.ref in refs
        }
        teacher_id = request.get("teacher_id")
        if decisions and runtime.store is not None and teacher_id:
            # A refusal works at once, not after publication; the lock orders it with the background update.
            changed = await apply_chat_feedback(
                ProfileStore(runtime.store), deps.profile_lock, teacher_id, decisions, deps.now()
            )
            if changed:
                emitter.step("emit", "finished", f"Профиль обновлён по вашему ответу: {len(changed)}")
        disputed = [
            pid
            for pid in [*state.get("disputed_preference_ids", []), *decisions]
            if decisions.get(pid, "unclear") == "unclear"
        ]
        if draft is not None:
            emitter.draft(draft)
        emit_text(emitter, proposal.message)
        return {
            "reply": proposal.message,
            "draft_event": draft,
            "handled_rule_ids": sorted(cited_rule_ids(proposal)),
            "handled_preference_ids": sorted(
                {parsed[0] for ref in cited_preference_refs(proposal) if (parsed := parse_preference_ref(ref))}
                | {pid for pid, decision in decisions.items() if decision != "resume"}
            ),
            "disputed_preference_ids": sorted(set(disputed)),
            "scratch": [],
            "history": [
                {"role": "teacher", "text": request.get("text") or f"Сгенерировать вопросы ({request.get('kind')})"},
                {"role": "assistant", "text": proposal.message},
            ],
        }

    graph = StateGraph(AssignmentState)
    graph.add_node("load_context", load_context)
    graph.add_node("select_preferences", select_preferences)
    graph.add_node("respond", respond)
    graph.add_node("validate", validate)
    graph.add_node("repair", repair)
    graph.add_node("fail", fail)
    graph.add_node("emit", emit)
    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "select_preferences")
    graph.add_edge("select_preferences", "respond")
    graph.add_edge("respond", "validate")
    graph.add_conditional_edges("validate", after_validate, ["emit", "repair", "fail"])
    graph.add_edge("repair", "validate")
    graph.add_edge("emit", END)
    graph.add_edge("fail", END)
    return graph.compile(checkpointer=checkpointer, store=store)
