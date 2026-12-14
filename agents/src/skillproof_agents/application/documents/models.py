"""Parsed document representation shared by tools and /documents/inspect."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class OutlineSection:
    id: str
    title: str
    level: int
    page_start: int
    page_end: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "level": self.level,
            "page_start": self.page_start,
            "page_end": self.page_end,
        }


@dataclass(slots=True)
class ParsedDocument:
    sha256: str
    content_type: str
    pages: list[str]
    outline: list[OutlineSection] = field(default_factory=list)
    # TXT has no pages: chunks are references by line ranges.
    line_based: bool = False
    page_line_starts: list[int] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def text(self) -> str:
        return "\n\n".join(self.pages)

    def section(self, section_id: str) -> OutlineSection | None:
        return next((s for s in self.outline if s.id == section_id), None)

    def section_for_page(self, page: int) -> OutlineSection | None:
        candidates = [s for s in self.outline if s.page_start <= page <= s.page_end]
        return max(candidates, key=lambda s: (s.level, s.page_start), default=None)

    def page_ref(self, page: int) -> str:
        if self.line_based:
            start = self.page_line_starts[page - 1] if self.page_line_starts else 1
            end = start + self.pages[page - 1].count("\n")
            return f"строки {start}–{end}"
        return f"стр. {page}"
