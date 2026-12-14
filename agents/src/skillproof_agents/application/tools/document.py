"""Document tools: outline, read and search with page or line references."""

from pydantic import Field

from skillproof_agents.application.documents.models import ParsedDocument
from skillproof_agents.application.documents.search import search_document
from skillproof_agents.application.tools.base import (
    EvidenceDraft,
    ToolArgs,
    ToolContext,
    ToolFailure,
    ToolResultData,
    ToolSpec,
    require_document,
)
from skillproof_agents.application.tools.masking import mask_text, truncate
from skillproof_agents.domain.tools import EvidenceKind

MAX_PAGES_PER_READ = 5


def page_range_ref(doc: ParsedDocument, start: int, end: int, title: str | None) -> str:
    if doc.line_based:
        first = doc.page_ref(start).split(" ", 1)[1].split("–")[0]
        last = doc.page_ref(end).split("–")[-1]
        ref = f"строки {first}–{last}"
    else:
        ref = f"стр. {start}" if start == end else f"стр. {start}–{end}"
    return f"{ref}, раздел «{title}»" if title else ref


class DocOutlineArgs(ToolArgs):
    pass


async def doc_outline(ctx: ToolContext, _args: DocOutlineArgs) -> ToolResultData:
    doc = require_document(ctx)
    return ToolResultData(
        result={
            "name": ctx.document_name,
            "page_count": doc.page_count,
            "unit": "lines" if doc.line_based else "pages",
            "sections": [s.to_dict() for s in doc.outline],
        }
    )


class DocReadArgs(ToolArgs):
    section_id: str | None = None
    page_from: int | None = Field(default=None, ge=1)
    page_to: int | None = Field(default=None, ge=1)


async def doc_read(ctx: ToolContext, args: DocReadArgs) -> ToolResultData:
    doc = require_document(ctx)
    title: str | None = None
    if args.section_id:
        section = doc.section(args.section_id)
        if section is None:
            raise ToolFailure(f"Раздел {args.section_id} не найден")
        start, end, title = section.page_start, section.page_end, section.title
    else:
        start = args.page_from or 1
        end = args.page_to or start
    if start > doc.page_count:
        raise ToolFailure(f"В документе {doc.page_count} стр.")
    end = min(end, doc.page_count, start + MAX_PAGES_PER_READ - 1)
    text = mask_text("\n\n".join(doc.pages[start - 1 : end]))
    ref = page_range_ref(doc, start, end, title)
    return ToolResultData(
        result={
            "section_id": args.section_id,
            "title": title,
            "page_start": start,
            "page_end": end,
            "ref": ref,
            "text": truncate(text, ctx.settings.output_limit),
        },
        evidence=[EvidenceDraft(EvidenceKind.PAGE, ref, truncate(text, 400))],
    )


class DocSearchArgs(ToolArgs):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=5, ge=1, le=10)


async def doc_search(ctx: ToolContext, args: DocSearchArgs) -> ToolResultData:
    doc = require_document(ctx)
    hits = search_document(doc, args.query, limit=args.limit)
    matches = []
    evidence: list[EvidenceDraft] = []
    for hit in hits:
        section = doc.section_for_page(hit.page)
        if hit.is_heading and section is not None:
            ref = page_range_ref(doc, section.page_start, section.page_end, section.title)
        else:
            ref = page_range_ref(doc, hit.page, hit.page, hit.section_title)
        excerpt = mask_text(hit.excerpt)
        matches.append({"ref": ref, "page": hit.page, "excerpt": excerpt, "heading": hit.is_heading})
        if len(evidence) < 3:
            evidence.append(EvidenceDraft(EvidenceKind.PAGE, ref, excerpt))
    return ToolResultData(result={"query": args.query, "matches": matches}, evidence=evidence)


DOCUMENT_TOOLS = [
    ToolSpec(
        name="doc_outline",
        description="Оглавление документа: разделы и страницы (для TXT — строки).",
        args_model=DocOutlineArgs,
        handler=doc_outline,
    ),
    ToolSpec(
        name="doc_read",
        description="Прочитать раздел документа по id или диапазон страниц (до 5 страниц).",
        args_model=DocReadArgs,
        handler=doc_read,
    ),
    ToolSpec(
        name="doc_search",
        description="Найти фрагменты документа по ключевым словам, со ссылками на страницы.",
        args_model=DocSearchArgs,
        handler=doc_search,
    ),
]
