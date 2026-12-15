"""Background profile update after a publication: collect -> extract -> verify -> save.

The model only describes observations and proposes which known preference they paraphrase. Ownership,
evidence links, scope limits, counting of independent assignments and activation are decided in code.
"""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, TypedDict
from uuid import UUID, uuid4

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel, Field

from skillproof_agents.application.dto import ProfileUpdateRequest, PublishedRequirement
from skillproof_agents.application.graphs.common.llm import TokenUsage, context_message, invoke_structured
from skillproof_agents.application.graphs.profile.store import ProfileStore
from skillproof_agents.application.interfaces.llm import StructuredMethod
from skillproof_agents.application.interfaces.locks import ProfileLock
from skillproof_agents.application.prompts import Prompt
from skillproof_agents.domain.profile import (
    Confirmation,
    Preference,
    PreferenceKind,
    PreferenceScope,
    PreferenceState,
    parse_preference_ref,
)

CONFIRMING_SIGNALS = frozenset({"request", "correction", "question"})
REVOKED_REASON = "Преподаватель попросил больше не предлагать"
# Generic words allowed in a general preference; any other Latin identifier is treated as a subject detail.
_GENERIC_LATIN = frozenset({"api", "http", "json", "rest", "ui", "id", "crud"})
_SPECIFIC = re.compile(r"\d|/|«|»|\"|`")
_LATIN_WORD = re.compile(r"[A-Za-z_][A-Za-z_]{2,}")


class ObservationOut(BaseModel):
    statement: str = Field(description="Обобщённый подход без предметных деталей этой работы")
    applies_when: str = Field(description="Когда предпочтение уместно")
    action: str = Field(description="Как оно меняет следующий черновик")
    kind: Literal["formulation", "verification"]
    scope: Literal["general", "subject"]
    signal: Literal["request", "correction", "question", "agreement", "one_off", "revoke_future"]
    message_ids: list[str] = Field(default_factory=list, description="message_id реплик преподавателя")
    requirement_ids: list[str] = Field(default_factory=list, description="id опубликованных требований")
    matches_preference_id: str | None = Field(default=None, description="id из known_preferences при совпадении")


class ObservationsOut(BaseModel):
    observations: list[ObservationOut] = Field(default_factory=list)


Turn = dict[str, Any]
LoadTurnsFn = Callable[[ProfileUpdateRequest], Awaitable[list[Turn]]]


@dataclass(slots=True)
class ProfileDeps:
    model: BaseChatModel
    structured_method: StructuredMethod
    prompt: Prompt
    usage: TokenUsage
    load_turns: LoadTurnsFn
    lock: ProfileLock
    now: Callable[[], datetime]
    run_id: UUID


class ProfileState(TypedDict, total=False):
    request: dict[str, Any]
    turns: list[Turn]
    known: list[dict[str, Any]]
    observations: list[dict[str, Any]]
    accepted: list[dict[str, Any]]
    dropped: list[dict[str, str]]
    skipped: str | None
    result: dict[str, Any]


def too_specific(*texts: str) -> bool:
    """A general preference must not carry values, routes, quotes or identifiers of the old assignment."""
    for text in texts:
        if _SPECIFIC.search(text):
            return True
        if any(w.lower() not in _GENERIC_LATIN for w in _LATIN_WORD.findall(text)):
            return True
    return False


def _norm(text: str | None) -> str:
    return " ".join((text or "").lower().replace("ё", "е").split()).rstrip(".")


def _same(a: str | None, b: str | None) -> bool:
    x, y = _norm(a), _norm(b)
    if not x or not y:
        return False
    return x == y or (min(len(x), len(y)) >= 20 and (x in y or y in x))


def _linked_to_messages(requirement: PublishedRequirement, message_ids: list[str], turns: list[Turn]) -> bool:
    """The published point must come from the teacher's reply, not merely exist in the same assignment.

    Accepted links: a chat source pointing at one of the messages, or a later agent proposal (after the earliest
    cited message) whose wording or check survived into the published version. A manual edit alone is not tied to
    any reply, so it does not link.
    """
    refs = {f"message:{m}" for m in message_ids}
    if any(s.kind == "chat" and s.ref in refs for s in requirement.sources):
        return True
    positions = [i for i, t in enumerate(turns) if t["message_id"] in message_ids]
    if not positions:
        return False
    for turn in turns[min(positions) + 1 :]:
        for op in turn.get("proposed", []):
            if _same(op.get("text"), requirement.text) or _same(op.get("check_hint"), requirement.check_hint):
                return True
    return False


def verify_observations(
    observations: list[ObservationOut],
    *,
    request: ProfileUpdateRequest,
    turns: list[Turn],
    known: dict[str, Preference],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Code checks of every model observation. Returns (accepted, dropped-with-reason)."""
    teacher_ids = {t["message_id"] for t in turns if t["role"] == "teacher"}
    requirements = {r.id: r for r in request.requirements}
    accepted: list[dict[str, Any]] = []
    dropped: list[dict[str, str]] = []

    def drop(obs: ObservationOut, reason: str) -> None:
        dropped.append({"statement": obs.statement[:300], "reason": reason})

    for obs in observations:
        messages = [m for m in obs.message_ids if m in teacher_ids]
        if not messages:
            drop(obs, "нет реплики преподавателя из этого чата при включённой памяти")
            continue
        match = known.get(obs.matches_preference_id or "")
        if obs.signal == "revoke_future":
            if match is None:
                drop(obs, "отказ без известного предпочтения")
                continue
            accepted.append({"action": "revoke", "preference_id": match.id, "message_ids": messages})
            continue
        if obs.signal not in CONFIRMING_SIGNALS:
            drop(obs, f"сигнал {obs.signal} не подтверждает предпочтение")
            continue
        if not obs.statement.strip() or not obs.action.strip():
            drop(obs, "пустая формулировка")
            continue
        if match is not None and match.state is PreferenceState.DELETED:
            drop(obs, "предпочтение удалено преподавателем и не восстанавливается")
            continue
        supporting: list[str] = []
        for requirement_id in obs.requirement_ids:
            requirement = requirements.get(requirement_id)
            if requirement is None:
                continue
            # A point added from this very preference does not confirm it again.
            from_profile = {
                parsed[0]
                for s in requirement.sources
                if s.kind == "profile" and (parsed := parse_preference_ref(s.ref)) is not None
            }
            refs = {f"message:{m}" for m in messages}
            repeated_in_chat = any(s.kind == "chat" and s.ref in refs for s in requirement.sources)
            if match is not None and match.id in from_profile and not repeated_in_chat:
                # A point the profile suggested, published as is or edited by hand, does not confirm the
                # preference again: only a new reply of the teacher in the chat does.
                continue
            if not _linked_to_messages(requirement, messages, turns):
                continue
            supporting.append(requirement_id)
        if not supporting:
            drop(obs, "не подтверждено опубликованным требованием")
            continue
        scope = PreferenceScope(obs.scope)
        if scope is PreferenceScope.GENERAL and too_specific(obs.statement, obs.applies_when, obs.action):
            scope = PreferenceScope.SUBJECT  # When in doubt the observation stays inside the discipline.
        if match is not None:
            scope = match.scope
        accepted.append(
            {
                "action": "confirm",
                "preference_id": match.id if match is not None else None,
                "statement": obs.statement.strip(),
                "applies_when": obs.applies_when.strip(),
                "do": obs.action.strip(),
                "kind": obs.kind,
                "scope": scope.value,
                "message_ids": messages,
                "requirement_ids": supporting,
            }
        )
    return accepted, dropped


def build_profile_graph(deps: ProfileDeps, store: Any) -> CompiledStateGraph[Any, Any, Any, Any]:
    def request_of(state: ProfileState) -> ProfileUpdateRequest:
        return ProfileUpdateRequest.model_validate(state["request"])

    async def collect(state: ProfileState, runtime: Runtime[None]) -> ProfileState:
        request = request_of(state)
        assert runtime.store is not None
        profile = ProfileStore(runtime.store)
        record = await profile.assignment_record(request.teacher_id, request.assignment_id)
        if record is not None and int(record.get("version_number", 0)) > request.version_number:
            return {"skipped": "stale_version", "turns": [], "known": []}
        turns = await deps.load_turns(request)
        if not any(t["role"] == "teacher" for t in turns):
            return {"skipped": "no_teacher_turns", "turns": turns, "known": []}
        known = await profile.visible(request.teacher_id, request.discipline_id)
        return {"turns": turns, "known": [p.to_dict() for p in known], "skipped": None}

    def after_collect(state: ProfileState) -> Literal["extract", "save"]:
        return "save" if state.get("skipped") else "extract"

    async def extract(state: ProfileState) -> ProfileState:
        request = request_of(state)
        payload = {
            "turns": state["turns"],
            "published_requirements": [
                {
                    "id": r.id,
                    "text": r.text,
                    "check_hint": r.check_hint,
                    "sources": [s.kind for s in r.sources],
                }
                for r in request.requirements
            ],
            "known_preferences": [
                {
                    "id": p["id"],
                    "statement": p["statement"],
                    "applies_when": p["applies_when"],
                    "scope": p["scope"],
                    "state": p["state"],
                }
                for p in state.get("known", [])
            ],
        }
        result = await invoke_structured(
            deps.model,
            ObservationsOut,
            [SystemMessage(content=deps.prompt.text), context_message(payload)],
            method=deps.structured_method,
            retries=1,
            usage=deps.usage,
        )
        return {"observations": [o.model_dump() for o in result.observations]}

    async def verify(state: ProfileState) -> ProfileState:
        known = {p["id"]: Preference.from_dict(p) for p in state.get("known", [])}
        accepted, dropped = verify_observations(
            [ObservationOut.model_validate(o) for o in state.get("observations", [])],
            request=request_of(state),
            turns=state.get("turns", []),
            known=known,
        )
        return {"accepted": accepted, "dropped": dropped}

    async def save(state: ProfileState, runtime: Runtime[None]) -> ProfileState:
        request = request_of(state)
        assert runtime.store is not None
        profile = ProfileStore(runtime.store)
        if state.get("skipped"):
            return {"result": {"skipped": state["skipped"], "preferences": [], "dropped": []}}
        async with deps.lock.hold(request.teacher_id):
            record = await profile.assignment_record(request.teacher_id, request.assignment_id)
            if record is not None and int(record.get("version_number", 0)) > request.version_number:
                return {"result": {"skipped": "stale_version", "preferences": [], "dropped": []}}
            # Re-read under the lock: a parallel publication may have changed the profile meanwhile.
            current = {p.id: p for p in await profile.visible(request.teacher_id, request.discipline_id)}
            touched: dict[str, Preference] = {}
            now = deps.now()
            for item in state.get("accepted", []):
                preference = current.get(item.get("preference_id") or "")
                if item["action"] == "revoke":
                    if preference is not None and preference.state is not PreferenceState.DELETED:
                        if preference.state is not PreferenceState.SUSPENDED:
                            preference.state = PreferenceState.SUSPENDED
                            preference.state_reason = REVOKED_REASON
                            preference.version += 1
                            preference.updated_at = now
                        touched[preference.id] = preference
                    continue
                confirmation = Confirmation(
                    assignment_id=request.assignment_id,
                    discipline_id=request.discipline_id,
                    version_id=request.version_id,
                    version_number=request.version_number,
                    message_ids=item["message_ids"],
                    requirement_ids=item["requirement_ids"],
                )
                if preference is None and item.get("preference_id"):
                    continue  # Deleted or moved concurrently: never resurrect.
                if preference is None:
                    scope = PreferenceScope(item["scope"])
                    preference = Preference(
                        id=str(uuid4()),
                        teacher_id=request.teacher_id,
                        scope=scope,
                        discipline_id=request.discipline_id if scope is PreferenceScope.SUBJECT else None,
                        kind=PreferenceKind(item["kind"]),
                        statement=item["statement"],
                        applies_when=item["applies_when"],
                        action=item["do"],
                        created_at=now,
                        updated_at=now,
                    )
                    current[preference.id] = preference
                if preference.state is PreferenceState.DELETED:
                    continue
                changed = preference.confirm(confirmation)
                wording = (item["statement"], item["applies_when"], item["do"])
                if (
                    item.get("preference_id")
                    and not preference.edited_by_teacher
                    and wording != (preference.statement, preference.applies_when, preference.action)
                ):
                    # The merged observation is phrased to cover the earlier cases too; a teacher's own wording wins.
                    preference.statement, preference.applies_when, preference.action = wording
                    preference.version += 1
                    changed = True
                if preference.recompute_state():
                    preference.version += 1
                    changed = True
                if changed:
                    preference.updated_at = now
                touched[preference.id] = preference
            confirmed_now = {
                pid
                for pid, p in touched.items()
                if any(
                    c.assignment_id == request.assignment_id and c.version_number == request.version_number
                    for c in p.confirmations
                )
            }
            for preference in current.values():
                # A newer publication of the same assignment no longer supports this preference: its earlier
                # contribution is withdrawn, so a point the teacher dropped stops counting towards activation.
                if preference.id in confirmed_now or preference.state is PreferenceState.DELETED:
                    continue
                if preference.withdraw(request.assignment_id, request.version_number - 1):
                    preference.version += 1
                    if preference.recompute_state():
                        preference.version += 1
                    preference.updated_at = now
                    touched[preference.id] = preference
            for preference in touched.values():
                await profile.put(preference)
            await profile.put_assignment_record(
                request.teacher_id,
                request.assignment_id,
                {
                    "version_id": request.version_id,
                    "version_number": request.version_number,
                    "run_id": str(deps.run_id),
                    "processed_at": now.isoformat(),
                    "preference_ids": sorted(touched),
                    "dropped": state.get("dropped", []),
                },
            )
        return {
            "result": {
                "skipped": None,
                "preferences": [
                    {
                        "id": p.id,
                        "scope": p.scope.value,
                        "state": p.state.value,
                        "version": p.version,
                        "independent_assignments": p.independent_assignments,
                    }
                    for p in touched.values()
                ],
                "dropped": state.get("dropped", []),
            }
        }

    graph = StateGraph(ProfileState)
    graph.add_node("collect", collect)
    graph.add_node("extract", extract)
    graph.add_node("verify", verify)
    graph.add_node("save", save)
    graph.add_edge(START, "collect")
    graph.add_conditional_edges("collect", after_collect, ["extract", "save"])
    graph.add_edge("extract", "verify")
    graph.add_edge("verify", "save")
    graph.add_edge("save", END)
    return graph.compile(store=store)
