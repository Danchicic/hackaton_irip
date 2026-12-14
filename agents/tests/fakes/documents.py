"""Helpers to build parsed documents from the synthetic fixtures."""

import hashlib
from pathlib import Path

from skillproof_agents.application.documents.models import ParsedDocument
from skillproof_agents.application.dto import DocumentRef
from skillproof_agents.infrastructure.documents.parser import DefaultDocumentParser

FIXTURES = Path(__file__).parent.parent / "fixtures"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def fixture_ref(name: str, url: str | None = None) -> DocumentRef:
    data = fixture_bytes(name)
    return DocumentRef(
        url=url or f"http://files.test/{name}",
        sha256=hashlib.sha256(data).hexdigest(),
        content_type="application/pdf",
        original_name=name,
    )


def parse_fixture(name: str) -> ParsedDocument:
    data = fixture_bytes(name)
    return DefaultDocumentParser().parse(
        data, sha256=hashlib.sha256(data).hexdigest(), content_type="application/pdf", name=name
    )


class FixtureLoader:
    """LoadDocumentFn that serves fixtures by original_name and counts loads."""

    def __init__(self) -> None:
        self.loads: list[str] = []

    async def __call__(self, ref: DocumentRef) -> ParsedDocument:
        self.loads.append(ref.original_name or "")
        return parse_fixture(ref.original_name or "")
