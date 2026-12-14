"""Token shingles + Jaccard similarity (section 8.1)."""

import io
import re
import uuid
import zipfile
from collections.abc import Sequence

from skillproof.application.interfaces.similarity import SimilarityChecker, SimilarityOutcome

SHINGLE = 5
MAX_ARCHIVE_TEXT = 2_000_000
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
    ".yml",
    ".yaml",
    ".toml",
    ".sh",
    ".md",
    ".txt",
    ".json",
    ".xml",
    ".gradle",
    ".dockerfile",
}
SKIP_DIRS = ("node_modules/", ".git/", "dist/", "build/", "vendor/", "__pycache__/", ".venv/", "venv/")
_COMMENTS = re.compile(r"//[^\n]*|/\*.*?\*/|#[^\n]*|<!--.*?-->", re.S)
_TOKENS = re.compile(r"\w+|[^\w\s]", re.U)


def normalize(text: str) -> list[str]:
    return _TOKENS.findall(_COMMENTS.sub(" ", text.lower()))


def shingles(tokens: list[str]) -> set[tuple[str, ...]]:
    if len(tokens) < SHINGLE:
        return {tuple(tokens)} if tokens else set()
    return {tuple(tokens[i : i + SHINGLE]) for i in range(len(tokens) - SHINGLE + 1)}


class ShingleSimilarityChecker(SimilarityChecker):
    def text_from_archive(self, archive: bytes) -> str:
        parts: list[str] = []
        size = 0
        with zipfile.ZipFile(io.BytesIO(archive)) as zf:
            for info in sorted(zf.infolist(), key=lambda i: i.filename):
                name = info.filename.lower()
                if info.is_dir() or any(skip in name for skip in SKIP_DIRS):
                    continue
                ext = "." + name.rsplit(".", 1)[-1] if "." in name else ""
                if ext not in CODE_EXTENSIONS and not name.endswith("dockerfile"):
                    continue
                if name.endswith(("package-lock.json", "yarn.lock", "poetry.lock", "uv.lock")):
                    continue
                data = zf.read(info)[: MAX_ARCHIVE_TEXT - size]
                parts.append(data.decode("utf-8", errors="ignore"))
                size += len(data)
                if size >= MAX_ARCHIVE_TEXT:
                    break
        return "\n".join(parts)

    def compare(
        self, subject: str, candidates: Sequence[tuple[uuid.UUID, str]], template: str | None
    ) -> SimilarityOutcome:
        own = shingles(normalize(subject))
        if template:
            own -= shingles(normalize(template))
        if not own:
            return SimilarityOutcome(score=0.0)
        best = 0.0
        matches = []
        for attempt_id, text in candidates:
            other = shingles(normalize(text))
            if not other:
                continue
            common = own & other
            score = len(common) / len(own | other)
            containment = len(common) / len(own)
            value = max(score, containment * 0.9)
            if value > 0.05:
                sample = [" ".join(s) for s in list(common)[:3]]
                matches.append({"attempt_id": str(attempt_id), "score": round(value, 4), "fragments": sample})
            best = max(best, value)
        matches.sort(key=lambda m: float(str(m["score"])), reverse=True)
        return SimilarityOutcome(score=round(min(best, 1.0), 4), matches=matches[:5])
