from skillproof_agents.application.documents.search import search_document
from skillproof_agents.infrastructure.documents.parser import DefaultDocumentParser
from tests.fakes.documents import parse_fixture


def test_pdf_outline_and_pages() -> None:
    document = parse_fixture("otchet_lab3.pdf")
    assert document.page_count == 4
    assert [s.title for s in document.outline][:2] == ["Введение", "Архитектура системы"]
    hits = search_document(document, "где описана архитектура")
    assert hits[0].page == 2


def test_txt_uses_line_references() -> None:
    text = "\n".join(["1. Введение", "текст"] + ["строка"] * 70 + ["2. Архитектура", "слои и модули"])
    document = DefaultDocumentParser().parse(text.encode(), sha256="x", content_type="text/plain", name="a.txt")
    assert document.line_based and document.page_count == 2
    assert document.page_ref(2).startswith("строки 61")
    assert any(s.title == "2. Архитектура" for s in document.outline)
