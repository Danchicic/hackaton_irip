"""Lightweight keyword search over a parsed document (Russian-friendly prefix stems)."""

import re
from dataclasses import dataclass

from skillproof_agents.application.documents.models import ParsedDocument

_WORD = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+")
STOP_WORDS = frozenset(
    (
        "и в во на по для при что как где это из от до или не ни же ли бы его её их мы вы они он она "
        "the a an of to in on for and or is are be with by описан описана описано описаны указан "
        "найди найти покажи расскажи есть какой какая какие каком"
    ).split()
)


def stems(text: str) -> list[str]:
    result: list[str] = []
    for word in _WORD.findall(text.lower().replace("ё", "е")):
        if len(word) < 3 or word in STOP_WORDS:
            continue
        stem = word if len(word) <= 5 else word[: max(5, len(word) - 3)]
        if stem not in result:
            result.append(stem)
    return result


@dataclass(slots=True)
class SearchHit:
    page: int
    line: int
    excerpt: str
    score: float
    section_title: str | None
    is_heading: bool = False


def search_document(document: ParsedDocument, query: str, *, limit: int = 5) -> list[SearchHit]:
    query_stems = stems(query)
    if not query_stems:
        return []
    hits: list[SearchHit] = []
    for section in document.outline:
        title_stems = stems(section.title)
        matched = sum(1 for q in query_stems if any(t.startswith(q) or q.startswith(t) for t in title_stems))
        if matched:
            hits.append(
                SearchHit(
                    page=section.page_start,
                    line=0,
                    excerpt=section.title,
                    score=matched * 2.0 + 1.0,
                    section_title=section.title,
                    is_heading=True,
                )
            )
    for page_no, page in enumerate(document.pages, start=1):
        lines = page.splitlines()
        for idx, line in enumerate(lines):
            line_stems = stems(line)
            if not line_stems:
                continue
            matched = sum(1 for q in query_stems if any(t.startswith(q) for t in line_stems))
            if not matched:
                continue
            context = " ".join(x.strip() for x in lines[max(0, idx - 1) : idx + 2] if x.strip())
            page_section = document.section_for_page(page_no)
            hits.append(
                SearchHit(
                    page=page_no,
                    line=idx + 1,
                    excerpt=context[:400],
                    score=float(matched),
                    section_title=page_section.title if page_section else None,
                )
            )
    hits.sort(key=lambda h: (-h.score, h.page, h.line))
    unique: list[SearchHit] = []
    seen: set[tuple[int, str]] = set()
    for hit in hits:
        key = (hit.page, hit.excerpt[:80])
        if key in seen:
            continue
        seen.add(key)
        unique.append(hit)
        if len(unique) >= limit:
            break
    return unique
