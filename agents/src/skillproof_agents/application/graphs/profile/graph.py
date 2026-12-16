"""Background profile update after a publication: collect -> extract -> verify -> save (-> collect on conflict).

The model only describes observations and proposes which known preference they paraphrase. Ownership,
evidence links, scope limits, counting of independent assignments and activation are decided in code.

Concurrency: `collect` remembers the version of every visible preference; `save` compares it with the profile
under the teacher lock and, if another writer changed it meanwhile, goes back to `collect` so that the model
matches the observation against the current profile (two parallel publications give one preference).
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
from skillproof_agents.application.graphs.common.llm import (
    StructuredOutputError,
    TokenUsage,
    context_message,
    invoke_structured,
)
from skillproof_agents.application.graphs.profile.store import ProfileStore
from skillproof_agents.application.interfaces.llm import StructuredMethod
from skillproof_agents.application.interfaces.locks import ProfileLock
from skillproof_agents.application.prompts import Prompt
from skillproof_agents.application.runs.errors import AgentRunError
from skillproof_agents.domain.profile import (
    REVOKED_REASON,
    Confirmation,
    Preference,
    PreferenceKind,
    PreferenceScope,
    PreferenceState,
    normalize_text,
    parse_preference_ref,
    requirement_digests,
)

CONFIRMING_SIGNALS = frozenset({"request", "correction", "question"})
# Rounds of collect -> save when other writers keep changing the profile; then the run fails and is safe to retry.
MAX_SAVE_ROUNDS = 3
# Generic words allowed in a general preference; any other Latin identifier is treated as a subject detail.
_GENERIC_LATIN = frozenset({"api", "http", "json", "rest", "ui", "id", "crud"})
_SPECIFIC = re.compile(r"\d|/|«|»|\"|`")
_LATIN_WORD = re.compile(r"[A-Za-z_][A-Za-z_]{2,}")
# The reason a write was refused in one assignment (a duplicate, a taken seat, a full course) is a subject detail:
# a general preference named after it does not reach the next assignment with another reason (rule 4 of the prompt).
_REFUSAL_REASON = re.compile(r"уникальн|дубл|конфликт|занят|лимит|переполн|заполнен", re.IGNORECASE)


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
    requires_state_change: bool = Field(
        default=False,
        description="true, если подход имеет смысл только для операций, которые создают, изменяют или удаляют данные",
    )


class ObservationsOut(BaseModel):
    observations: list[ObservationOut] = Field(default_factory=list)


def narrow_generalizations(out: ObservationsOut) -> list[str]:
    """General observations must be named after what the refused operation could do to the data, not why it was
    refused here; otherwise the preference never applies to a refusal with another reason."""
    return [
        f"observations[{index}]: для scope=general не называй причину отказа (уникальность, дубликат, конфликт, "
        "занятость, лимит): обобщи до «отклонённая операция, которая могла изменить данные» во всех трёх полях"
        for index, obs in enumerate(out.observations)
        if obs.scope == "general"
        and any(_REFUSAL_REASON.search(t) for t in (obs.statement, obs.applies_when, obs.action))
    ]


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
    # Turns of the assignment chat. A teacher reply written with the profile switched off is only a marker
    # {"message_id", "role": "skipped"}: no text, never shown to the model, never evidence.
    turns: list[Turn]
    known: list[dict[str, Any]]
    # preference id -> version as read by `collect`; `save` writes only if the profile is still the same.
    snapshot: dict[str, int]
    round: int
    conflict: bool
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


def _same(a: str | None, b: str | None) -> bool:
    x, y = normalize_text(a), normalize_text(b)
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
    skipped = {f"message:{t['message_id']}" for t in turns if t["role"] == "skipped"}
    if any(s.kind == "chat" and s.ref in skipped for s in requirement.sources):
        return False  # The point came from a reply written with the profile off: a later answer only repeats it.
    positions = [i for i, t in enumerate(turns) if t["message_id"] in message_ids]
    if not positions:
        return False
    for turn in turns[min(positions) + 1 :]:
        if turn["role"] == "skipped":
            break  # Answers after a skipped reply may carry what was said with the profile off.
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
                "requires_state_change": obs.requires_state_change,
                "message_ids": messages,
                "requirement_ids": supporting,
            }
        )
    return accepted, dropped


def _digests(requirements: list[PublishedRequirement]) -> list[str]:
    return sorted({d for r in requirements for d in requirement_digests(r.text, r.check_hint)})


def carried_requirements(confirmation: Confirmation, requirements: list[PublishedRequirement]) -> list[str]:
    """Points of a new version that continue the points which supported an older one.

    A new version copies its points with new ids, so continuity is the same id, a chat source on the same reply
    (copied with the point), the same normalised wording, or the same check if no other point has it.
    """
    refs = {f"message:{m}" for m in confirmation.message_ids}
    digests = set(confirmation.requirement_digests)
    checks: dict[str, int] = {}
    for r in requirements:
        for d in requirement_digests(None, r.check_hint):
            checks[d] = checks.get(d, 0) + 1
    carried: list[str] = []
    for r in requirements:
        text_digest = set(requirement_digests(r.text, None))
        check_digest = {d for d in requirement_digests(None, r.check_hint) if checks[d] == 1}
        if (
            r.id in confirmation.requirement_ids
            or any(s.kind == "chat" and s.ref in refs for s in r.sources)
            or digests & (text_digest | check_digest)
        ):
            carried.append(r.id)
    return carried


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
        known = await profile.visible(request.teacher_id, request.discipline_id)
        return {
            "turns": turns,
            "known": [p.to_dict() for p in known],
            "snapshot": {p.id: p.version for p in known},
            "skipped": None,
            "conflict": False,
            "observations": [],
            "accepted": [],
            "dropped": [],
        }

    def after_collect(state: ProfileState) -> Literal["extract", "save"]:
        # Without a teacher reply there is nothing to extract, but `save` still reviews what an older version
        # of this assignment contributed: a republication without a chat may drop or keep a point.
        if state.get("skipped") or not any(t["role"] == "teacher" for t in state.get("turns", [])):
            return "save"
        return "extract"

    async def extract(state: ProfileState) -> ProfileState:
        request = request_of(state)
        payload = {
            "turns": [t for t in state["turns"] if t["role"] in ("teacher", "assistant")],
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
        messages = [SystemMessage(content=deps.prompt.text), context_message(payload)]
        try:
            result = await invoke_structured(
                deps.model,
                ObservationsOut,
                messages,
                method=deps.structured_method,
                validate=narrow_generalizations,
                retries=2,
                usage=deps.usage,
            )
        except StructuredOutputError:
            # The wording stayed narrow: keep the observation anyway (verify still checks its evidence) rather
            # than lose the teacher's reply; a narrow preference only applies less often.
            result = await invoke_structured(
                deps.model, ObservationsOut, messages, method=deps.structured_method, retries=1, usage=deps.usage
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
        requirements = {r.id: r for r in request.requirements}
        async with deps.lock.hold(request.teacher_id):
            record = await profile.assignment_record(request.teacher_id, request.assignment_id)
            if record is not None and int(record.get("version_number", 0)) > request.version_number:
                return {"result": {"skipped": "stale_version", "preferences": [], "dropped": []}}
            # Re-read under the lock: a parallel publication, a teacher's edit or deletion may have changed the
            # profile since `collect`. Then the observations were matched against an outdated profile: redo them.
            visible = await profile.visible(request.teacher_id, request.discipline_id)
            if {p.id: p.version for p in visible} != state.get("snapshot", {}):
                rounds = state.get("round", 0) + 1
                if rounds >= MAX_SAVE_ROUNDS:
                    raise AgentRunError("profile.conflict", "Профиль меняется параллельно, обработка будет повторена")
                return {"conflict": True, "round": rounds}
            current = {p.id: p for p in visible}
            touched: dict[str, Preference] = {}
            now = deps.now()

            def bump(preference: Preference) -> None:
                # Every write raises the version: that is what parallel writers compare.
                preference.version += 1
                preference.updated_at = now
                touched[preference.id] = preference

            for item in state.get("accepted", []):
                preference = current.get(item.get("preference_id") or "")
                if item["action"] == "revoke":
                    if (
                        preference is not None
                        and preference.state is not PreferenceState.DELETED
                        and (preference.state is not PreferenceState.SUSPENDED or preference.is_disputed)
                    ):
                        preference.state = PreferenceState.SUSPENDED
                        preference.state_reason = REVOKED_REASON
                        bump(preference)
                    continue
                supporting = [requirements[r] for r in item["requirement_ids"] if r in requirements]
                confirmation = Confirmation(
                    assignment_id=request.assignment_id,
                    discipline_id=request.discipline_id,
                    version_id=request.version_id,
                    version_number=request.version_number,
                    message_ids=item["message_ids"],
                    requirement_ids=item["requirement_ids"],
                    requirement_digests=_digests(supporting),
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
                        requires_state_change=bool(item.get("requires_state_change")),
                        created_at=now,
                        updated_at=now,
                        version=0,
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
                    # The merged wording must still be admissible for the record's scope: a general preference
                    # keeps its generalisation instead of taking a route or a status code of one assignment.
                    and not (preference.scope is PreferenceScope.GENERAL and too_specific(*wording))
                ):
                    # The merged observation is phrased to cover the earlier cases too; a teacher's own wording wins.
                    preference.statement, preference.applies_when, preference.action = wording
                    changed = True
                if item.get("requires_state_change") and not preference.requires_state_change:
                    preference.requires_state_change = True
                    changed = True
                changed = preference.recompute_state() or changed
                if changed:
                    bump(preference)
            confirmed_now = {
                pid
                for pid, p in current.items()
                if any(
                    c.assignment_id == request.assignment_id and c.version_number == request.version_number
                    for c in p.confirmations
                )
                and pid in touched
            }
            for preference in current.values():
                # A newer publication of the same assignment: an earlier contribution stays only while its points
                # are still published (ids change between versions), otherwise it is withdrawn.
                if preference.id in confirmed_now or preference.state is PreferenceState.DELETED:
                    continue
                earlier = next(
                    (
                        c
                        for c in preference.confirmations
                        if c.assignment_id == request.assignment_id and c.version_number < request.version_number
                    ),
                    None,
                )
                if earlier is None:
                    continue
                carried = carried_requirements(earlier, request.requirements)
                if carried:
                    preference.confirm(
                        Confirmation(
                            assignment_id=request.assignment_id,
                            discipline_id=request.discipline_id,
                            version_id=request.version_id,
                            version_number=request.version_number,
                            message_ids=list(earlier.message_ids),
                            requirement_ids=carried,
                            requirement_digests=_digests([requirements[r] for r in carried]),
                        )
                    )
                else:
                    preference.withdraw(request.assignment_id, request.version_number - 1)
                    preference.recompute_state()
                bump(preference)
            await profile.put_many(
                list(touched.values()),
                (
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
                ),
            )
        return {
            "conflict": False,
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
            },
        }

    def after_save(state: ProfileState) -> Literal["collect", "__end__"]:
        return "collect" if state.get("conflict") else "__end__"

    graph = StateGraph(ProfileState)
    graph.add_node("collect", collect)
    graph.add_node("extract", extract)
    graph.add_node("verify", verify)
    graph.add_node("save", save)
    graph.add_edge(START, "collect")
    graph.add_conditional_edges("collect", after_collect, ["extract", "save"])
    graph.add_edge("extract", "verify")
    graph.add_edge("verify", "save")
    graph.add_conditional_edges("save", after_save, ["collect", END])
    return graph.compile(store=store)
