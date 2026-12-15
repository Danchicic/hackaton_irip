"""Token shingles over normalized code with line mapping (section 8.1).

Identifiers, numbers and string literals are normalized, so renaming variables does not hide a copy.
Shingles of the teacher's template are excluded on both sides. A match keeps the place in both versions:
file and line range, so the teacher can look at the code instead of trusting a percentage.
"""

import io
import keyword
import re
import uuid
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from skillproof.application.interfaces.similarity import SimilarityChecker, SimilarityOutcome, SourceFiles

SHINGLE = 10
MAX_ARCHIVE_TEXT = 2_000_000
MAX_FRAGMENTS = 10
MIN_FRAGMENT_TOKENS = 8
CODE_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".java",
    ".kt",
    ".go",
    ".rs",
    ".cs",
    ".cpp",
    ".c",
    ".h",
    ".hpp",
    ".php",
    ".rb",
    ".swift",
    ".sql",
    ".html",
    ".css",
    ".scss",
    ".vue",
    ".sh",
}
SKIP_DIRS = ("node_modules/", ".git/", "dist/", "build/", "vendor/", "__pycache__/", ".venv/", "venv/")
# Words that carry structure in common languages; every other identifier becomes one placeholder.
KEYWORDS = frozenset(keyword.kwlist) | {
    "function", "const", "let", "var", "new", "this", "null", "undefined", "typeof", "switch", "case",
    "default", "do", "public", "private", "protected", "static", "void", "int", "long", "float", "double",
    "bool", "boolean", "string", "char", "struct", "interface", "extends", "implements", "package",
    "throw", "throws", "catch", "func", "go", "defer", "fn", "impl", "mut", "match", "select", "from",
    "where", "insert", "update", "delete", "join", "true", "false",
}  # fmt: skip
_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/|#[^\n]*|<!--.*?-->", re.S)
_STRING = re.compile(r"\"\"\".*?\"\"\"|'''.*?'''|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`[^`]*`", re.S)
_TOKEN = re.compile(r"[A-Za-z_А-Яа-яЁё][\wЁё]*|\d[\w.]*|[^\w\s]", re.U)


@dataclass(frozen=True, slots=True)
class Token:
    value: str
    file: int
    line: int


def _blank(match: re.Match[str]) -> str:
    """Drop a comment but keep its newlines, so line numbers stay true."""
    return "\n" * match.group(0).count("\n") or " "


def _string_token(match: re.Match[str]) -> str:
    return " STR " + "\n" * match.group(0).count("\n")


def tokenize(files: SourceFiles) -> list[Token]:
    tokens: list[Token] = []
    for index, (_, text) in enumerate(files):
        text = _STRING.sub(_string_token, text)
        text = _COMMENT.sub(_blank, text)
        for number, line in enumerate(text.splitlines(), start=1):
            for raw in _TOKEN.findall(line):
                if raw == "STR":
                    value = "S"
                elif raw[0].isdigit():
                    value = "0"
                elif raw[0].isalpha() or raw[0] == "_":
                    value = raw if raw.lower() in KEYWORDS else "v"
                else:
                    value = raw
                tokens.append(Token(value, index, number))
    return tokens


def _hashes(tokens: list[Token]) -> list[int]:
    if len(tokens) < SHINGLE:
        return []
    # A shingle never spans two files: that is not a fragment anyone could look at.
    return [
        hash(tuple(t.value for t in tokens[i : i + SHINGLE])) if tokens[i].file == tokens[i + SHINGLE - 1].file else 0
        for i in range(len(tokens) - SHINGLE + 1)
    ]


@dataclass(slots=True)
class _Prepared:
    files: SourceFiles
    tokens: list[Token]
    hashes: list[int]
    first: dict[int, int]  # shingle hash -> first position
    template: list[bool]  # token lies inside a template shingle

    @classmethod
    def of(cls, files: SourceFiles, excluded: set[int]) -> _Prepared:
        tokens = tokenize(files)
        raw = _hashes(tokens)
        template = [False] * len(tokens)
        for i, h in enumerate(raw):
            if h and h in excluded:
                for j in range(i, i + SHINGLE):
                    template[j] = True
        hashes = [0 if h in excluded else h for h in raw]
        first: dict[int, int] = {}
        for i, h in enumerate(hashes):
            if h:
                first.setdefault(h, i)
        return cls(files, tokens, hashes, first, template)


class ShingleSimilarityChecker(SimilarityChecker):
    def sources_from_archive(self, archive: bytes) -> SourceFiles:
        files: SourceFiles = []
        size = 0
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            for info in sorted(zf.infolist(), key=lambda i: i.filename):
                name = info.filename.lower()
                if info.is_dir() or any(skip in "/" + name for skip in ("/" + d for d in SKIP_DIRS)):
                    continue
                ext = "." + name.rsplit(".", 1)[-1] if "." in name.rsplit("/", 1)[-1] else ""
                if ext not in CODE_EXTENSIONS:
                    continue
                data = zf.read(info)[: MAX_ARCHIVE_TEXT - size]
                files.append((info.filename, data.decode("utf-8", errors="ignore")))
                size += len(data)
                if size >= MAX_ARCHIVE_TEXT:
                    break
        return files

    def compare(
        self, subject: SourceFiles, candidates: Sequence[tuple[uuid.UUID, SourceFiles]], template: SourceFiles | None
    ) -> SimilarityOutcome:
        excluded = {h for h in _hashes(tokenize(template)) if h} if template else set()
        own = _Prepared.of(subject, excluded)
        own_set = {h for h in own.hashes if h}
        if not own_set:
            return SimilarityOutcome(score=0.0)
        best = 0.0
        matches: list[dict[str, Any]] = []
        for attempt_id, files in candidates:
            other = _Prepared.of(files, excluded)
            other_set = {h for h in other.hashes if h}
            if not other_set:
                continue
            common = own_set & other_set
            if not common:
                continue
            covered = _covered(own, common)
            own_tokens = _covered(own, own_set)
            jaccard = len(common) / len(own_set | other_set)
            containment = covered / own_tokens if own_tokens else 0.0
            value = round(min(max(jaccard, containment) if covered else 0.0, 1.0), 4)
            fragments = _fragments(own, other, common)
            if value > 0.05 and fragments:
                matches.append({"attempt_id": str(attempt_id), "score": value, "fragments": fragments})
            else:
                value = 0.0
            best = max(best, value)
        matches.sort(key=lambda m: float(m["score"]), reverse=True)
        return SimilarityOutcome(score=round(best, 4), matches=matches[:5])


def _covered(prepared: _Prepared, hashes: set[int]) -> int:
    """Number of the student's own tokens (outside the template) inside shingles from ``hashes``."""
    marked = [False] * len(prepared.tokens)
    for i, h in enumerate(prepared.hashes):
        if h in hashes:
            for j in range(i, i + SHINGLE):
                marked[j] = not prepared.template[j]
    return sum(marked)


def _fragments(own: _Prepared, other: _Prepared, common: set[int]) -> list[dict[str, Any]]:
    """Runs of consecutive matching shingles, as line ranges in both versions."""
    runs: list[tuple[int, int, int]] = []  # (own start, other start, shingles)
    i = 0
    while i < len(own.hashes):
        h = own.hashes[i]
        if h not in common:
            i += 1
            continue
        j = other.first[h]
        length = 1
        while (
            i + length < len(own.hashes)
            and j + length < len(other.hashes)
            and own.hashes[i + length]
            and own.hashes[i + length] == other.hashes[j + length]
        ):
            length += 1
        runs.append((i, j, length))
        i += length
    runs.sort(key=lambda r: r[2], reverse=True)
    result = []
    for i, j, length in runs[:MAX_FRAGMENTS]:
        # A boundary shingle may start inside the template (e.g. the given function signature): the fragment
        # shows only the student's own code, so template tokens at both ends are trimmed.
        span = length + SHINGLE - 1
        head = 0
        while head < span - 1 and own.template[i + head]:
            head += 1
        tail = 0
        while tail < span - head - 1 and own.template[i + span - 1 - tail]:
            tail += 1
        if span - head - tail < MIN_FRAGMENT_TOKENS:
            continue
        a_first, a_last = own.tokens[i + head], own.tokens[i + span - 1 - tail]
        b_first, b_last = other.tokens[j + head], other.tokens[j + span - 1 - tail]
        result.append(
            {
                "a": {"path": own.files[a_first.file][0], "start": a_first.line, "end": a_last.line},
                "b": {"path": other.files[b_first.file][0], "start": b_first.line, "end": b_last.line},
                "tokens": length + SHINGLE - 1,
            }
        )
    return sorted(result, key=_fragment_order)


def _fragment_order(fragment: dict[str, Any]) -> tuple[str, int]:
    side: dict[str, Any] = fragment["a"]
    return str(side["path"]), int(side["start"])
