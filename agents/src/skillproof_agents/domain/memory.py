"""Teacher long-term memory rules."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID


@dataclass(slots=True)
class MemoryRule:
    id: UUID
    teacher_id: str
    discipline_id: str
    text: str
    version: int
    is_active: bool
    created_at: datetime
    updated_at: datetime
    source_ref: str | None = None
    source: dict[str, Any] = field(default_factory=dict)
    indexed_version: int | None = None

    @property
    def is_legacy_requirement_copy(self) -> bool:
        """Copy of a published requirement made by the old publish sync (``requirement:<version>:<id>``).

        Such records are kept as data but never act as rules: one old remark must not bypass the
        two-assignment threshold of inferred preferences (docs/specs/skillproof-long-term-memory.md).
        """
        return bool(self.source_ref and self.source_ref.startswith("requirement:"))

    @property
    def needs_indexing(self) -> bool:
        return self.is_active and self.indexed_version != self.version

    def to_public(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "teacher_id": self.teacher_id,
            "discipline_id": self.discipline_id,
            "text": self.text,
            "version": self.version,
            "is_active": self.is_active,
            "source_ref": self.source_ref,
            "source": self.source,
            "indexed": self.indexed_version == self.version,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
