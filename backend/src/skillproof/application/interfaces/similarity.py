import uuid
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

# (path inside the version, text) of the source files that take part in the comparison
SourceFiles = list[tuple[str, str]]


@dataclass(frozen=True, slots=True)
class SimilarityOutcome:
    score: float
    matches: list[dict[str, Any]] = field(default_factory=list)


class SimilarityChecker(ABC):
    @abstractmethod
    def sources_from_archive(self, archive: bytes) -> SourceFiles:
        """Source files of a zip archive that take part in the comparison."""

    @abstractmethod
    def compare(
        self, subject: SourceFiles, candidates: Sequence[tuple[uuid.UUID, SourceFiles]], template: SourceFiles | None
    ) -> SimilarityOutcome:
        """Compare with other attempts; template fragments are excluded. Matches carry line ranges of both sides."""
