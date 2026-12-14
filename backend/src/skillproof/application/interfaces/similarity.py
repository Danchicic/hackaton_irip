import uuid
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class SimilarityOutcome:
    score: float
    matches: list[dict[str, Any]] = field(default_factory=list)


class SimilarityChecker(ABC):
    @abstractmethod
    def text_from_archive(self, archive: bytes) -> str:
        """Concatenated, normalized source code of a zip archive."""

    @abstractmethod
    def compare(
        self, subject: str, candidates: Sequence[tuple[uuid.UUID, str]], template: str | None
    ) -> SimilarityOutcome:
        """Compare normalized text with other attempts; ``template`` fragments are excluded."""
