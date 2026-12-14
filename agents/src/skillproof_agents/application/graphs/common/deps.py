"""Dependencies passed to graphs at build time."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from uuid import UUID

from langchain_core.language_models import BaseChatModel

from skillproof_agents.application.documents.models import ParsedDocument
from skillproof_agents.application.dto import DocumentRef
from skillproof_agents.application.graphs.common.llm import TokenUsage
from skillproof_agents.application.interfaces.journal import ToolJournal
from skillproof_agents.application.interfaces.llm import StructuredMethod
from skillproof_agents.application.prompts import Prompt
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.tools.base import ToolSettings
from skillproof_agents.application.tools.executor import ToolBudget

LoadDocumentFn = Callable[[DocumentRef], Awaitable[ParsedDocument]]


@dataclass(slots=True)
class GraphDeps:
    run_id: UUID
    model: BaseChatModel
    structured_method: StructuredMethod
    prompt: Prompt
    journal: ToolJournal
    emitter: RunEmitter
    tool_settings: ToolSettings
    budget: ToolBudget
    usage: TokenUsage
    max_steps: int
    load_document: LoadDocumentFn
    _documents: dict[str, ParsedDocument] = field(default_factory=dict)

    async def document(self, ref: DocumentRef) -> ParsedDocument:
        """Lazy and cached: graphs resumed from a checkpoint reload the document on demand."""
        cached = self._documents.get(ref.sha256)
        if cached is None:
            cached = await self.load_document(ref)
            self._documents[ref.sha256] = cached
        return cached
