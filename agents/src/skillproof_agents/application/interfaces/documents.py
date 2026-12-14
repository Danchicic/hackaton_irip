"""Document download and parsing."""

from abc import ABC, abstractmethod

from skillproof_agents.application.documents.models import ParsedDocument
from skillproof_agents.application.dto import DocumentRef


class DocumentError(Exception):
    def __init__(self, message: str, *, code: str = "document.invalid") -> None:
        super().__init__(message)
        self.code = code


class DocumentSource(ABC):
    @abstractmethod
    async def fetch(self, ref: DocumentRef) -> bytes:
        """Download the file and verify sha256. Raises DocumentError."""


class DocumentParser(ABC):
    @abstractmethod
    def parse(self, data: bytes, *, sha256: str, content_type: str, name: str | None) -> ParsedDocument:
        """Extract pages and outline. Raises DocumentError."""
