"""Individual questions are about this implementation: each one points at the code it asks about."""

from typing import Any

QUESTIONS_INSTRUCTION = (
    "Каждый вопрос — о коде этой работы. Укажи requirement_id требования, к которому относится вопрос, "
    "и в basis назови файл и строки из подтверждений этого требования (kind=file, ref вида путь:строки)."
)


def _path(ref: str) -> str:
    return ref.split(":", 1)[0].strip()


def file_refs(requirements: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Requirement id -> file references from the tool evidence of this run (`app/server.py:60-80`)."""
    refs: dict[str, list[str]] = {}
    for requirement in requirements:
        found = [
            str(e.get("ref"))
            for e in requirement.get("evidence") or []
            if isinstance(e, dict) and e.get("kind") == "file" and e.get("ref")
        ]
        if found:
            refs[str(requirement.get("id"))] = list(dict.fromkeys(found))
    return refs


def _endpoints(requirements: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Requirement id -> request lines its tool evidence touched (`POST /register`), status and arrows dropped."""
    found: dict[str, set[str]] = {}
    for requirement in requirements:
        for e in requirement.get("evidence") or []:
            if isinstance(e, dict) and e.get("kind") == "http" and e.get("ref"):
                line = " ".join(str(e["ref"]).split()[:2]).upper()
                found.setdefault(str(requirement.get("id")), set()).add(line)
    return found


def bind_to_code(questions: list[dict[str, Any]], requirements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Make the code location of a question explicit in its basis.

    The location is always a tool fact of this run, never the model's text, chosen in this order:
    the file evidence of the question's requirement; else that of a requirement whose checks hit the same request
    (`POST /register`); else the first file of the work the checks read. A basis that already cites one of those
    files is kept as is.
    """
    by_requirement = file_refs(requirements)
    endpoints = _endpoints(requirements)
    known = {_path(ref) for refs in by_requirement.values() for ref in refs}
    any_file = next((refs[0] for refs in by_requirement.values()), None)
    bound = []
    for question in questions:
        basis = str(question.get("basis") or "").strip()
        requirement_id = str(question.get("requirement_id"))
        refs = by_requirement.get(requirement_id, [])
        if not refs:
            mine = endpoints.get(requirement_id, set())
            refs = next((r for rid, r in by_requirement.items() if mine & endpoints.get(rid, set())), [])
        label = "Код"
        if not refs and any_file:
            refs, label = [any_file], "Код работы"
        if refs and not any(path and path in basis for path in known):
            basis = f"{basis.rstrip(' .')}. {label}: {refs[0]}" if basis else f"{label}: {refs[0]}"
        bound.append({**question, "basis": basis})
    return bound
