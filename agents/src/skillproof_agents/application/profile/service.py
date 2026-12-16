"""Teacher preference profile: background update after publication, and view/correct/delete for the teacher."""

from typing import Any

import structlog
from langgraph.store.base import BaseStore

from skillproof_agents.application.dto import PreferenceUpdate, ProfileUpdateRequest
from skillproof_agents.application.graphs.common.llm import StructuredOutputError, TokenUsage
from skillproof_agents.application.graphs.profile.graph import ProfileDeps, Turn, build_profile_graph
from skillproof_agents.application.graphs.profile.store import ProfileStore
from skillproof_agents.application.interfaces.clock import Clock
from skillproof_agents.application.interfaces.llm import ChatModelFactory
from skillproof_agents.application.interfaces.locks import ProfileLock
from skillproof_agents.application.interfaces.uow import UnitOfWorkFactory
from skillproof_agents.application.prompts import load_prompt
from skillproof_agents.application.runs.errors import AgentRunError
from skillproof_agents.application.runs.service import RunService
from skillproof_agents.domain.chat import ChatKind, ChatRole
from skillproof_agents.domain.errors import NotFoundError
from skillproof_agents.domain.profile import Preference, PreferenceState
from skillproof_agents.domain.runs import AgentName, AgentRun, RunOperation

logger = structlog.get_logger(__name__)

TEACHER_TEXT_LIMIT = 2000
ASSISTANT_TEXT_LIMIT = 1200


class ProfileService:
    def __init__(
        self,
        *,
        uow: UnitOfWorkFactory,
        runs: RunService,
        store: BaseStore,
        lock: ProfileLock,
        models: ChatModelFactory,
        clock: Clock,
        token_budget: int,
    ) -> None:
        self._uow = uow
        self._runs = runs
        self._store = store
        self._profile = ProfileStore(store)
        self._lock = lock
        self._models = models
        self._clock = clock
        self._token_budget = token_budget

    # --- background update ---------------------------------------------------------------------------

    async def start_update(self, idempotency_key: str, request: ProfileUpdateRequest) -> AgentRun:
        run, _ = await self._runs.create(
            agent=AgentName.ASSIGNMENT,
            operation=RunOperation.PROFILE_UPDATE,
            idempotency_key=idempotency_key,
            input=request.model_dump(mode="json"),
            context={"assignment_id": request.assignment_id, "version_id": request.version_id},
        )
        return run

    async def load_turns(self, request: ProfileUpdateRequest) -> list[Turn]:
        """Assignment chat turns written with memory enabled. Question generation and other chats are excluded."""
        if request.session_id is None:
            return []
        async with self._uow() as uow:
            session = await uow.chats.get_session(request.session_id)
            if session is None:
                return []
            if (
                session.kind is not ChatKind.ASSIGNMENT
                or session.teacher_id != request.teacher_id
                or session.discipline_id != request.discipline_id
            ):
                raise AgentRunError("profile.session_mismatch", "Чат не принадлежит преподавателю и дисциплине")
            runs = {r.id: r for r in await uow.runs.list_for_session(session.id)}
            messages = await uow.chats.list_messages(session.id)
        turns: list[Turn] = []
        for message in messages:
            run = runs.get(message.run_id) if message.run_id else None
            if run is None or run.operation is not RunOperation.ASSIGNMENT_MESSAGE:
                continue
            if run.input.get("use_memory") is False:
                # Turns written with the profile switched off never feed observations. Only a marker of the
                # teacher's reply is kept: later answers must not carry it into the analysis.
                if message.role is ChatRole.TEACHER:
                    turns.append({"message_id": str(message.id), "role": "skipped"})
                continue
            if message.role is ChatRole.TEACHER:
                turns.append(
                    {"message_id": str(message.id), "role": "teacher", "text": message.text[:TEACHER_TEXT_LIMIT]}
                )
                continue
            if message.run_status != "completed":
                continue
            proposed = [
                {k: op[k] for k in ("op", "text", "check_hint") if op.get(k)}
                for op in (message.draft or {}).get("requirement_ops", [])
            ][:12]
            turn: Turn = {
                "message_id": str(message.id),
                "role": "assistant",
                "text": message.text[:ASSISTANT_TEXT_LIMIT],
            }
            if proposed:
                turn["proposed"] = proposed
            turns.append(turn)
        return turns

    async def process(self, run: AgentRun) -> dict[str, Any]:
        request = ProfileUpdateRequest.model_validate(run.input)
        prompt = load_prompt("profile")
        async with self._uow() as uow:
            await uow.runs.mark_running(run.id, prompt_version=prompt.version, model=self._models.model_name)
            await uow.commit()
        deps = ProfileDeps(
            model=self._models.create(),
            structured_method=self._models.structured_method,
            prompt=prompt,
            usage=TokenUsage(self._token_budget),
            load_turns=self.load_turns,
            lock=self._lock,
            now=self._clock.now,
            run_id=run.id,
        )
        graph = build_profile_graph(deps, self._store)
        try:
            state = await graph.ainvoke({"request": request.model_dump(mode="json")})
        except StructuredOutputError as exc:
            # Nothing was written: the previous profile stays intact and a retry is safe.
            raise AgentRunError("profile.invalid_output", str(exc)[:500]) from exc
        except AgentRunError:
            raise
        except Exception as exc:
            # The model provider (or another dependency) is unavailable before `save`: nothing was written either.
            logger.warning("profile_update_failed", run_id=str(run.id), error=type(exc).__name__)
            raise AgentRunError("profile.unavailable", f"Анализ профиля недоступен: {type(exc).__name__}") from exc
        result: dict[str, Any] = state.get("result", {})
        logger.info(
            "profile_updated",
            run_id=str(run.id),
            assignment_id=request.assignment_id,
            version=request.version_number,
            skipped=result.get("skipped"),
            preferences=[(p["id"], p["state"], p["version"]) for p in result.get("preferences", [])],
            dropped=len(result.get("dropped", [])),
        )
        return result

    # --- teacher view -------------------------------------------------------------------------------

    async def list(self, teacher_id: str, discipline_ids: list[str]) -> list[Preference]:
        items = await self._profile.general(teacher_id)
        for discipline_id in dict.fromkeys(discipline_ids):
            items.extend(await self._profile.subject(teacher_id, discipline_id))
        return [p for p in items if p.state is not PreferenceState.DELETED]

    async def _owned(self, teacher_id: str, preference_id: str) -> Preference:
        preference = await self._profile.get(teacher_id, preference_id)
        if preference is None or preference.state is PreferenceState.DELETED:
            raise NotFoundError("Предпочтение не найдено", code="preference.not_found")
        return preference

    async def get(self, teacher_id: str, preference_id: str) -> Preference:
        return await self._owned(teacher_id, preference_id)

    async def update(self, teacher_id: str, preference_id: str, data: PreferenceUpdate) -> Preference:
        async with self._lock.hold(teacher_id):
            preference = await self._owned(teacher_id, preference_id)
            changes = data.model_dump(exclude_unset=True, exclude_none=True)
            if "statement" in changes:
                preference.statement = changes["statement"].strip()
            if "applies_when" in changes:
                preference.applies_when = changes["applies_when"].strip()
            if "action" in changes:
                preference.action = changes["action"].strip()
            if changes:
                # A teacher's correction is final: the background update never rewrites the wording.
                preference.edited_by_teacher = True
                preference.version += 1
                preference.updated_at = self._clock.now()
                await self._profile.put(preference)
            return preference

    async def delete(self, teacher_id: str, preference_id: str) -> None:
        async with self._lock.hold(teacher_id):
            preference = await self._owned(teacher_id, preference_id)
            preference.state = PreferenceState.DELETED
            preference.state_reason = "Удалено преподавателем"
            preference.version += 1
            preference.updated_at = self._clock.now()
            await self._profile.put(preference)


def preference_view(preference: Preference) -> dict[str, Any]:
    """Teacher-facing view: wording, scope, state and which assignments support it (ids only, no chat text)."""
    return {
        "id": preference.id,
        "scope": preference.scope.value,
        "discipline_id": preference.discipline_id,
        "kind": preference.kind.value,
        "statement": preference.statement,
        "applies_when": preference.applies_when,
        "action": preference.action,
        "state": preference.state.value,
        "state_reason": preference.state_reason,
        "version": preference.version,
        "edited_by_teacher": preference.edited_by_teacher,
        "confirmations": [
            {
                "assignment_id": c.assignment_id,
                "discipline_id": c.discipline_id,
                "version_id": c.version_id,
                "version_number": c.version_number,
                "message_count": len(c.message_ids),
                "requirement_ids": c.requirement_ids,
            }
            for c in preference.confirmations
        ],
        "updated_at": preference.updated_at.isoformat(),
    }


__all__ = ["ProfileService", "preference_view"]
