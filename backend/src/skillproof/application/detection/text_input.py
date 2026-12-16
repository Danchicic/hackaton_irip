"""Which text of a report goes to the Russian ModernBERT detector (spec 04, «Документ → … ModernBERT»).

The text comes from the agent service's ``/documents/inspect`` (one parser for the whole system) together with
``text_truncated``. Removed before the detector: the service's truncation note, explicit code blocks and the
methodology of the same assignment version repeated in the report (paragraph and sentence match).
"""

import re
from dataclasses import dataclass

# ``truncate()`` of the agent service appends this note when the text is cut.
TRUNCATION_NOTE = re.compile(r"^\s*…\s*\[обрезано(?: начало)?, всего \d+ символов\]\s*$", re.MULTILINE)
FENCE = re.compile(r"^\s*(```|~~~)")
CYRILLIC = re.compile(r"[А-Яа-яЁё]")
LATIN = re.compile(r"[A-Za-z]")
LETTER = re.compile(r"[^\W\d_]")
# A line of program code: no Cyrillic, and the shape of a statement, a declaration or a block brace.
CODE_LINE = re.compile(
    r"""^\s*(
        \#include\b | \#define\b | import\s+[\w.]+ | from\s+[\w.]+\s+import\b | package\s+[\w.]+\s*; |
        (def|class|public|private|protected|static|return|for|while|if|else|elif|try|except|catch|switch|case)\b.* |
        .*[;{}]\s*(//.*)?$ | .*\)\s*:\s*$ | [\w.\[\]]+\s*(=|\+=|-=|\*=|/=)\s*\S.* | [{}()\[\];]+
    )\s*$""",
    re.VERBOSE,
)
MIN_CODE_RUN = 3  # consecutive code lines that make an explicit block in a document without fences
SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
MIN_SENTENCE_WORDS = 4  # shorter sentences (headings, «Вывод.») are too common to be called a copy
RUSSIAN_SHARE = 0.5  # share of Cyrillic among letters


@dataclass(frozen=True, slots=True)
class PreparedText:
    text: str
    extracted_chars: int  # text from the parser, without the truncation note
    source_truncated: bool  # the parser cut the document: its full size is unknown
    excluded_methodology_chars: int
    excluded_code_chars: int
    methodology_applied: bool

    def payload(self) -> dict[str, object]:
        return {"kind": "text", "text": self.text}

    def coverage(self) -> dict[str, object]:
        return {
            "extracted_chars": self.extracted_chars,
            "sent_chars": len(self.text),
            "source_truncated": self.source_truncated,
            "excluded_methodology_chars": self.excluded_methodology_chars,
            "excluded_code_chars": self.excluded_code_chars,
            "methodology_applied": self.methodology_applied,
        }


def _normalize(text: str) -> str:
    text = text.lower().replace("ё", "е")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _join_hyphenation(text: str) -> str:
    """``мето-\\nдичка`` from PDF line breaks → ``методичка``."""
    return re.sub(r"(\w)-\n(\w)", r"\1\2", text)


def _paragraphs(text: str) -> list[str]:
    return [p for p in re.split(r"\n\s*\n", text) if p.strip()]


def _sentences(paragraph: str) -> list[str]:
    return [s for s in SENTENCE_END.split(paragraph.strip()) if s.strip()]


def strip_code(text: str) -> tuple[str, int]:
    """Drop fenced blocks and runs of code lines. Returns the text and the number of removed characters."""
    lines = text.split("\n")
    keep = [True] * len(lines)
    inside = False
    for index, line in enumerate(lines):
        if FENCE.match(line):
            keep[index] = False
            inside = not inside
        elif inside:
            keep[index] = False
    run: list[int] = []
    for index, line in enumerate([*lines, ""]):
        is_code = index < len(lines) and keep[index] and line.strip() != ""
        is_code = is_code and not CYRILLIC.search(line) and CODE_LINE.match(line) is not None
        if is_code:
            run.append(index)
            continue
        if len(run) >= MIN_CODE_RUN:
            for i in run:
                keep[i] = False
        run = []
    removed = sum(len(line) + 1 for line, k in zip(lines, keep, strict=True) if not k)
    return "\n".join(line for line, k in zip(lines, keep, strict=True) if k), removed


class MethodologyIndex:
    """Paragraphs and sentences of the methodology, normalized for comparison."""

    def __init__(self, methodology: str) -> None:
        text = _join_hyphenation(TRUNCATION_NOTE.sub("", methodology))
        self.paragraphs = {_normalize(p) for p in _paragraphs(text)} - {""}
        self.sentences = {
            norm
            for p in _paragraphs(text)
            for s in _sentences(p)
            if len((norm := _normalize(s)).split()) >= MIN_SENTENCE_WORDS
        }
        # PDF extraction breaks lines inside sentences: compare sentences of the whole text too.
        flat = re.sub(r"\s+", " ", text)
        self.sentences |= {norm for s in _sentences(flat) if len((norm := _normalize(s)).split()) >= MIN_SENTENCE_WORDS}
        # Extracted PDFs often lose paragraph breaks, so a heading glues to the next sentence («Цель работы
        # Измерить …») and no sentence matches exactly: a copied fragment is also found inside the whole text.
        self._flat = f" {_normalize(flat)} "

    def _copied(self, fragment: str) -> bool:
        norm = _normalize(re.sub(r"\s+", " ", fragment))
        if norm in self.sentences or norm in self.paragraphs:
            return True
        return len(norm.split()) >= MIN_SENTENCE_WORDS and f" {norm} " in self._flat

    def strip(self, text: str) -> tuple[str, int]:
        kept_paragraphs: list[str] = []
        removed = 0
        for paragraph in _paragraphs(text):
            if _normalize(paragraph) in self.paragraphs or self._copied(paragraph):
                removed += len(paragraph)
                continue
            sentences = _sentences(paragraph)
            own = [s for s in sentences if not self._copied(s)]
            removed += sum(len(s) for s in sentences) - sum(len(s) for s in own)
            if own and "".join(own).strip():
                kept_paragraphs.append(" ".join(own) if len(own) != len(sentences) else paragraph.strip())
        return "\n\n".join(kept_paragraphs), removed


def prepare_text(extracted: str, *, source_truncated: bool, methodology: str | None) -> PreparedText:
    text = TRUNCATION_NOTE.sub("", extracted).replace("\r\n", "\n").replace("\r", "\n").strip()
    extracted_chars = len(text)
    text = _join_hyphenation(text)
    text, code_removed = strip_code(text)
    methodology_removed = 0
    index = MethodologyIndex(methodology) if methodology and methodology.strip() else None
    if index is not None:
        text, methodology_removed = index.strip(text)
    return PreparedText(
        text=text.strip(),
        extracted_chars=extracted_chars,
        source_truncated=source_truncated,
        excluded_methodology_chars=methodology_removed,
        excluded_code_chars=code_removed,
        methodology_applied=index is not None,
    )


def letters(text: str) -> int:
    return len(LETTER.findall(text))


def is_russian(text: str) -> bool:
    cyrillic, latin = len(CYRILLIC.findall(text)), len(LATIN.findall(text))
    return cyrillic + latin > 0 and cyrillic / (cyrillic + latin) >= RUSSIAN_SHARE
