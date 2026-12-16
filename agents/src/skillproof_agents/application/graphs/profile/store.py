"""Teacher profile in the LangGraph Store (AsyncPostgresStore in the service, InMemoryStore in tests).

Namespaces are always built in full on the server side from the verified teacher and discipline ids:
- ("teacher_profile", teacher, "general") — preferences that apply in every discipline of the teacher;
- ("teacher_profile", teacher, "subject", discipline) — preferences limited to one discipline;
- ("teacher_profile", teacher, "assignments") — per-assignment processing records, read only by the update graph;
- ("teacher_profile", teacher, "index") — preference id -> namespace, for edit and delete by id.
No read uses the bare ("teacher_profile", teacher) prefix, which would capture every discipline at once.
"""

from typing import Any

from langgraph.store.base import BaseStore, PutOp

from skillproof_agents.domain.profile import Preference, PreferenceScope

ROOT = "teacher_profile"
PAGE = 200


def general_ns(teacher_id: str) -> tuple[str, ...]:
    return (ROOT, teacher_id, "general")


def subject_ns(teacher_id: str, discipline_id: str) -> tuple[str, ...]:
    return (ROOT, teacher_id, "subject", discipline_id)


def assignments_ns(teacher_id: str) -> tuple[str, ...]:
    return (ROOT, teacher_id, "assignments")


def index_ns(teacher_id: str) -> tuple[str, ...]:
    return (ROOT, teacher_id, "index")


def namespace_of(preference: Preference) -> tuple[str, ...]:
    if preference.scope is PreferenceScope.GENERAL:
        return general_ns(preference.teacher_id)
    if not preference.discipline_id:
        raise ValueError("subject preference without discipline")
    return subject_ns(preference.teacher_id, preference.discipline_id)


class ProfileStore:
    def __init__(self, store: BaseStore) -> None:
        self._store = store

    async def _list(self, namespace: tuple[str, ...]) -> list[Preference]:
        items = await self._store.asearch(namespace, limit=PAGE)
        # asearch matches by prefix: keep only items stored exactly in this namespace.
        return [Preference.from_dict(item.value) for item in items if tuple(item.namespace) == namespace]

    async def general(self, teacher_id: str) -> list[Preference]:
        return await self._list(general_ns(teacher_id))

    async def subject(self, teacher_id: str, discipline_id: str) -> list[Preference]:
        return await self._list(subject_ns(teacher_id, discipline_id))

    async def visible(self, teacher_id: str, discipline_id: str) -> list[Preference]:
        """Everything that can concern an assignment of this discipline: general + this discipline only."""
        return [*await self.general(teacher_id), *await self.subject(teacher_id, discipline_id)]

    async def applicable(self, teacher_id: str, discipline_id: str) -> list[Preference]:
        return [p for p in await self.visible(teacher_id, discipline_id) if p.is_applicable]

    async def get(self, teacher_id: str, preference_id: str) -> Preference | None:
        located = await self._store.aget(index_ns(teacher_id), preference_id)
        if located is None:
            return None
        item = await self._store.aget(tuple(located.value["namespace"]), preference_id)
        if item is None:
            return None
        preference = Preference.from_dict(item.value)
        return preference if preference.teacher_id == teacher_id else None

    async def snapshot(self, teacher_id: str, discipline_id: str) -> dict[str, int]:
        """Version of every preference visible to the assignment: any change by another writer changes it."""
        return {p.id: p.version for p in await self.visible(teacher_id, discipline_id)}

    async def put(self, preference: Preference) -> None:
        await self.put_many([preference])

    async def put_many(
        self, preferences: list[Preference], record: tuple[str, str, dict[str, Any]] | None = None
    ) -> None:
        """Writes preferences (and the assignment record) in one store batch: one statement pipeline in Postgres."""
        ops: list[PutOp] = []
        for preference in preferences:
            namespace = namespace_of(preference)
            previous = await self._store.aget(index_ns(preference.teacher_id), preference.id)
            if previous is not None and tuple(previous.value["namespace"]) != namespace:
                ops.append(PutOp(tuple(previous.value["namespace"]), preference.id, None))
            ops.append(PutOp(namespace, preference.id, preference.to_dict(), index=False))
            ops.append(
                PutOp(index_ns(preference.teacher_id), preference.id, {"namespace": list(namespace)}, index=False)
            )
        if record is not None:
            teacher_id, assignment_id, value = record
            ops.append(PutOp(assignments_ns(teacher_id), assignment_id, value, index=False))
        if ops:
            await self._store.abatch(ops)

    async def assignment_record(self, teacher_id: str, assignment_id: str) -> dict[str, Any] | None:
        item = await self._store.aget(assignments_ns(teacher_id), assignment_id)
        return dict(item.value) if item is not None else None

    async def put_assignment_record(self, teacher_id: str, assignment_id: str, record: dict[str, Any]) -> None:
        await self._store.aput(assignments_ns(teacher_id), assignment_id, record, index=False)
