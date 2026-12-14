"""Document loading with a cache by sha256, shared by agents and /documents/inspect."""

from typing import Any

import structlog

from skillproof_agents.application.documents.models import ParsedDocument
from skillproof_agents.application.dto import DocumentRef
from skillproof_agents.application.interfaces.documents import DocumentParser, DocumentSource
from skillproof_agents.application.interfaces.uow import UnitOfWorkFactory
from skillproof_agents.application.tools.masking import truncate

logger = structlog.get_logger(__name__)


class DocumentService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        source: DocumentSource,
        parser: DocumentParser,
        *,
        text_limit: int,
    ) -> None:
        self._uow = uow_factory
        self._source = source
        self._parser = parser
        self._text_limit = text_limit

    async def load(self, ref: DocumentRef) -> ParsedDocument:
        sha = ref.sha256.lower()
        async with self._uow() as uow:
            cached = await uow.documents.get(sha)
        if cached is not None:
            return cached
        data = await self._source.fetch(ref)
        document = self._parser.parse(data, sha256=sha, content_type=ref.content_type, name=ref.original_name)
        async with self._uow() as uow:
            await uow.documents.put(document)
            await uow.commit()
        logger.info("document_parsed", sha256=sha[:12], pages=document.page_count)
        return document

    async def inspect(self, ref: DocumentRef) -> dict[str, Any]:
        document = await self.load(ref)
        text = document.text
        return {
            "sha256": document.sha256,
            "page_count": document.page_count,
            "outline": [{"title": s.title, "level": s.level, "page": s.page_start} for s in document.outline],
            "text": truncate(text, self._text_limit) if len(text) > self._text_limit else text,
            "text_truncated": len(text) > self._text_limit,
        }
