"""Teacher preference profile: preferences inferred from assignment chats (docs/specs/skillproof-long-term-memory.md).

One confirmation = one published assignment. A preference influences generation only once two different
assignments confirm it; the count, scope limits and state transitions are decided here, never by the model.
"""

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

ACTIVATION_THRESHOLD = 2
REVOKED_REASON = "Преподаватель попросил больше не предлагать"
# Contradictory replies in a chat: the preference is not applied until the teacher says where the refusal applies.
DISPUTED_REASON = "Ожидает уточнения: только в одной работе или больше не предлагать"


class PreferenceKind(StrEnum):
    FORMULATION = "formulation"
    VERIFICATION = "verification"


class PreferenceScope(StrEnum):
    GENERAL = "general"
    SUBJECT = "subject"


class PreferenceState(StrEnum):
    OBSERVED = "observed"
    ACTIVE = "active"
    # Stopped by the teacher ("больше не предлагай") or by contradictory replies: never applied automatically.
    SUSPENDED = "suspended"
    # Tombstone: keeps the confirmations so that reprocessing an old publication cannot resurrect it.
    DELETED = "deleted"


@dataclass(slots=True)
class Confirmation:
    assignment_id: str
    discipline_id: str
    version_id: str
    version_number: int
    message_ids: list[str] = field(default_factory=list)
    requirement_ids: list[str] = field(default_factory=list)
    # Digests of the supporting points (normalised text and check): a new version copies points with new ids,
    # the digest tells that the same point is still published. Hashes only, no text of the old assignment.
    requirement_digests: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "assignment_id": self.assignment_id,
            "discipline_id": self.discipline_id,
            "version_id": self.version_id,
            "version_number": self.version_number,
            "message_ids": list(self.message_ids),
            "requirement_ids": list(self.requirement_ids),
            "requirement_digests": list(self.requirement_digests),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Confirmation:
        return cls(
            assignment_id=str(data["assignment_id"]),
            discipline_id=str(data["discipline_id"]),
            version_id=str(data["version_id"]),
            version_number=int(data.get("version_number", 0)),
            message_ids=[str(m) for m in data.get("message_ids", [])],
            requirement_ids=[str(r) for r in data.get("requirement_ids", [])],
            requirement_digests=[str(d) for d in data.get("requirement_digests", [])],
        )


@dataclass(slots=True)
class Preference:
    id: str
    teacher_id: str
    scope: PreferenceScope
    kind: PreferenceKind
    statement: str
    applies_when: str
    action: str
    created_at: datetime
    updated_at: datetime
    discipline_id: str | None = None
    state: PreferenceState = PreferenceState.OBSERVED
    version: int = 1
    confirmations: list[Confirmation] = field(default_factory=list)
    edited_by_teacher: bool = False
    state_reason: str | None = None
    # Makes sense only for operations that create, change or delete data (e.g. "state is kept after a refusal"):
    # never offered for an assignment that only reads data.
    requires_state_change: bool = False

    @property
    def independent_assignments(self) -> int:
        return len({c.assignment_id for c in self.confirmations})

    @property
    def is_applicable(self) -> bool:
        return self.state is PreferenceState.ACTIVE

    def confirm(self, confirmation: Confirmation) -> bool:
        """Adds or replaces this assignment's contribution. Returns True when something changed."""
        previous = next((c for c in self.confirmations if c.assignment_id == confirmation.assignment_id), None)
        if previous is not None and previous.version_number > confirmation.version_number:
            return False  # A late task for an older version never overrides the newer one.
        if previous is not None and previous.to_dict() == confirmation.to_dict():
            return False
        self.confirmations = [c for c in self.confirmations if c.assignment_id != confirmation.assignment_id]
        self.confirmations.append(confirmation)
        return True

    def withdraw(self, assignment_id: str, version_number: int) -> bool:
        """The newest publication of an assignment no longer supports the preference: drop its contribution."""
        kept = [
            c
            for c in self.confirmations
            if not (c.assignment_id == assignment_id and c.version_number <= version_number)
        ]
        changed = len(kept) != len(self.confirmations)
        self.confirmations = kept
        return changed

    @property
    def is_disputed(self) -> bool:
        return self.state is PreferenceState.SUSPENDED and self.state_reason == DISPUTED_REASON

    def resume(self) -> bool:
        """A disputed preference is back once the teacher limited the refusal to one assignment."""
        if not self.is_disputed:
            return False
        self.state, self.state_reason = PreferenceState.OBSERVED, None
        self.recompute_state()
        return True

    def recompute_state(self) -> bool:
        """observed <-> active by the number of independent assignments. Teacher decisions are kept."""
        if self.state in (PreferenceState.DELETED, PreferenceState.SUSPENDED):
            return False
        target = (
            PreferenceState.ACTIVE if self.independent_assignments >= ACTIVATION_THRESHOLD else PreferenceState.OBSERVED
        )
        if target is self.state:
            return False
        self.state = target
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "teacher_id": self.teacher_id,
            "scope": self.scope.value,
            "discipline_id": self.discipline_id,
            "kind": self.kind.value,
            "statement": self.statement,
            "applies_when": self.applies_when,
            "action": self.action,
            "state": self.state.value,
            "state_reason": self.state_reason,
            "version": self.version,
            "confirmations": [c.to_dict() for c in self.confirmations],
            "edited_by_teacher": self.edited_by_teacher,
            "requires_state_change": self.requires_state_change,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Preference:
        return cls(
            id=str(data["id"]),
            teacher_id=str(data["teacher_id"]),
            scope=PreferenceScope(data["scope"]),
            discipline_id=data.get("discipline_id"),
            kind=PreferenceKind(data["kind"]),
            statement=str(data["statement"]),
            applies_when=str(data.get("applies_when") or ""),
            action=str(data.get("action") or ""),
            state=PreferenceState(data.get("state", PreferenceState.OBSERVED)),
            state_reason=data.get("state_reason"),
            version=int(data.get("version", 1)),
            confirmations=[Confirmation.from_dict(c) for c in data.get("confirmations", [])],
            edited_by_teacher=bool(data.get("edited_by_teacher")),
            requires_state_change=bool(data.get("requires_state_change")),
            created_at=datetime.fromisoformat(data["created_at"]),
            updated_at=datetime.fromisoformat(data["updated_at"]),
        )


def normalize_text(text: str | None) -> str:
    return " ".join((text or "").lower().replace("ё", "е").split()).rstrip(".")


def requirement_digests(text: str | None, check_hint: str | None) -> list[str]:
    """Digests of a published point's wording and check: either surviving into a new version keeps the point."""
    return [
        hashlib.sha256(f"{kind}:{value}".encode()).hexdigest()[:24]
        for kind, value in (("text", normalize_text(text)), ("check", normalize_text(check_hint)))
        if value
    ]


def preference_ref(preference: Preference) -> str:
    """Source ref of a draft requirement that applied this exact version of the preference."""
    return f"preference:{preference.id}@{preference.version}"


def parse_preference_ref(ref: str | None) -> tuple[str, int] | None:
    if not ref or not ref.startswith("preference:") or "@" not in ref:
        return None
    body = ref.removeprefix("preference:")
    pref_id, _, version = body.rpartition("@")
    if not pref_id or not version.isdigit():
        return None
    return pref_id, int(version)
