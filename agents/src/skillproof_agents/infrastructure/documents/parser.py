"""PDF, DOCX and TXT parsing into pages and an outline."""

import io
import re
import zipfile
from typing import Any

from skillproof_agents.application.documents.models import OutlineSection, ParsedDocument
from skillproof_agents.application.interfaces.documents import DocumentError, DocumentParser

TXT_LINES_PER_CHUNK = 60
DOCX_CHARS_PER_PAGE = 3000
_NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+([А-ЯЁA-Z][^.!?]{2,80})$")
_WORD_HEADING = re.compile(
    r"^(введение|заключение|архитектура|реализация|тестирование|выводы|цель работы|задание|"
    r"требования|описание|результаты|список литературы)\b.{0,60}$",
    re.IGNORECASE,
)


def _kind(content_type: str, name: str | None) -> str:
    lowered = (content_type or "").lower()
    suffix = (name or "").lower().rsplit(".", 1)[-1] if name and "." in name else ""
    if "pdf" in lowered or suffix == "pdf":
        return "pdf"
    if "wordprocessingml" in lowered or "msword" in lowered or suffix == "docx":
        return "docx"
    if lowered.startswith("text/") or suffix in ("txt", "md"):
        return "txt"
    raise DocumentError(f"Неподдерживаемый тип файла: {content_type}", code="document.unsupported_type")


def _normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def heading_level(line: str) -> int | None:
    line = line.strip()
    if not line or len(line) > 90 or line.endswith((".", ",", ";", ":")):
        return None
    if match := _NUMBERED_HEADING.match(line):
        return match.group(1).count(".") + 1
    if _WORD_HEADING.match(line):
        return 1
    return None


def heuristic_outline(pages: list[str]) -> list[OutlineSection]:
    found: list[tuple[str, int, int]] = []
    for number, page in enumerate(pages, start=1):
        for line in page.splitlines():
            level = heading_level(line)
            if level is not None:
                found.append((line.strip(), level, number))
    return close_sections(found, len(pages))


def close_sections(found: list[tuple[str, int, int]], page_count: int) -> list[OutlineSection]:
    sections: list[OutlineSection] = []
    for index, (title, level, page) in enumerate(found):
        end = page_count
        for _next_title, next_level, next_page in found[index + 1 :]:
            if next_level <= level:
                end = max(page, next_page - 1)
                break
        sections.append(
            OutlineSection(id=f"s{index + 1}", title=title[:200], level=level, page_start=page, page_end=end)
        )
    return sections


class DefaultDocumentParser(DocumentParser):
    def parse(self, data: bytes, *, sha256: str, content_type: str, name: str | None) -> ParsedDocument:
        kind = _kind(content_type, name)
        if kind == "pdf":
            return self._pdf(data, sha256)
        if kind == "docx":
            return self._docx(data, sha256)
        return self._txt(data, sha256)

    def _pdf(self, data: bytes, sha256: str) -> ParsedDocument:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        try:
            reader = PdfReader(io.BytesIO(data))
            pages = [_normalize(page.extract_text() or "") for page in reader.pages]
        except (PdfReadError, ValueError, KeyError) as exc:
            raise DocumentError(f"Не удалось прочитать PDF: {exc}", code="document.invalid") from exc
        outline = self._pdf_outline(reader, len(pages)) or heuristic_outline(pages)
        return ParsedDocument(sha256=sha256, content_type="application/pdf", pages=pages, outline=outline)

    @staticmethod
    def _pdf_outline(reader: Any, page_count: int) -> list[OutlineSection]:
        found: list[tuple[str, int, int]] = []

        def walk(items: list[Any], level: int) -> None:
            for item in items:
                if isinstance(item, list):
                    walk(item, level + 1)
                    continue
                try:
                    page = reader.get_destination_page_number(item)
                except Exception:  # noqa: BLE001 - broken bookmarks are skipped
                    continue
                if page is not None:
                    found.append((str(item.title), level, page + 1))

        try:
            walk(reader.outline, 1)
        except Exception:  # noqa: BLE001
            return []
        return close_sections(found, page_count)

    def _docx(self, data: bytes, sha256: str) -> ParsedDocument:
        import docx

        try:
            document = docx.Document(io.BytesIO(data))
        except (zipfile.BadZipFile, KeyError, ValueError) as exc:
            raise DocumentError(f"Не удалось прочитать DOCX: {exc}", code="document.invalid") from exc
        # DOCX has no fixed pages: explicit page breaks split pages, long text is chunked.
        pages: list[str] = []
        current: list[str] = []
        size = 0
        headings: list[tuple[str, int, int]] = []
        for paragraph in document.paragraphs:
            text = paragraph.text.strip()
            has_break = any(
                br.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type") == "page"
                for br in paragraph._p.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}br")
            )
            style = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
            if text and (style.startswith("heading") or style.startswith("заголовок") or style == "title"):
                digits = re.findall(r"\d+", style)
                headings.append((text, int(digits[0]) if digits else 1, len(pages) + 1))
            if text:
                current.append(text)
                size += len(text)
            if has_break or size >= DOCX_CHARS_PER_PAGE:
                pages.append(_normalize("\n".join(current)))
                current, size = [], 0
        if current or not pages:
            pages.append(_normalize("\n".join(current)))
        outline = close_sections(headings, len(pages)) if headings else heuristic_outline(pages)
        return ParsedDocument(
            sha256=sha256,
            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            pages=pages,
            outline=outline,
        )

    def _txt(self, data: bytes, sha256: str) -> ParsedDocument:
        for encoding in ("utf-8-sig", "cp1251"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise DocumentError("Не удалось определить кодировку текста", code="document.invalid")
        lines = text.replace("\r\n", "\n").split("\n")
        pages: list[str] = []
        starts: list[int] = []
        for start in range(0, max(len(lines), 1), TXT_LINES_PER_CHUNK):
            starts.append(start + 1)
            pages.append("\n".join(lines[start : start + TXT_LINES_PER_CHUNK]).rstrip())
        outline = heuristic_outline(pages)
        return ParsedDocument(
            sha256=sha256,
            content_type="text/plain",
            pages=pages,
            outline=outline,
            line_based=True,
            page_line_starts=starts,
        )
