"""Review result split into teacher and student parts (docs/agents/prd.md, section 8).

The student part is built from feedback items only, never by filtering the teacher part:
reference answers, the summary and hidden material cannot leak there by construction.
"""

import re
from typing import Any

from skillproof_agents.domain.review import RequirementStatus

_CODE_BLOCK = re.compile(
    r"```|^(\+\+\+ |--- a/|@@ |diff --git)|"
    r"^\s*(def |class |return |import |from \S+ import |function |const |let |var |public |private )",
    re.MULTILINE,
)
_WORD = re.compile(r"[\wА-Яа-яЁё]+")


def contains_code(text: str) -> bool:
    return bool(_CODE_BLOCK.search(text))


def leaks_reference(text: str, reference_answers: list[str]) -> bool:
    words = [w.lower() for w in _WORD.findall(text)]
    shingles = {" ".join(words[i : i + 6]) for i in range(max(0, len(words) - 5))}
    for answer in reference_answers:
        answer_words = [w.lower() for w in _WORD.findall(answer)]
        answer_shingles = {" ".join(answer_words[i : i + 6]) for i in range(max(0, len(answer_words) - 5))}
        if shingles & answer_shingles:
            return True
    return False


def feedback_violations(
    items: list[dict[str, Any]], requirement_ids: set[str], reference_answers: list[str]
) -> list[str]:
    errors: list[str] = []
    for index, item in enumerate(items):
        if item.get("requirement_id") not in requirement_ids:
            errors.append(f"items[{index}]: неизвестное требование {item.get('requirement_id')!r}")
        text = str(item.get("text", ""))
        if contains_code(text):
            errors.append(f"items[{index}]: замечание содержит код или дифф")
        if leaks_reference(text, reference_answers):
            errors.append(f"items[{index}]: замечание повторяет эталонный ответ")
    return errors


def build_teacher_result(
    *,
    verdicts: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    summary: str,
    questions: list[dict[str, Any]],
    partial_reason: str | None,
    scenarios: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    scenarios = scenarios or []
    used = {eid for v in [*verdicts, *scenarios] for eid in v.get("evidence_ids", [])}
    return {
        "requirements": [
            {
                "requirement_id": v["requirement_id"],
                "status": v["status"],
                "explanation": v["explanation"],
                "evidence_ids": v.get("evidence_ids", []),
                "assumptions": v.get("assumptions", []),
            }
            for v in verdicts
        ],
        "evidence": [e for e in evidence if e["id"] in used] + [e for e in evidence if e["id"] not in used],
        "summary": summary,
        "individual_questions": [
            {
                "text": q["text"],
                "basis": q["basis"],
                "reference_answer": q["reference_answer"],
                "requirement_id": q.get("requirement_id"),
            }
            for q in questions
        ],
        "requirements_passed": sum(1 for v in verdicts if v["status"] == RequirementStatus.PASSED),
        "requirements_total": len(verdicts),
        "partial_reason": partial_reason,
        # Approved check scenarios run on this submission; teacher-only, like hidden tests.
        "scenarios": scenarios,
    }


def build_student_result(feedback: list[dict[str, Any]]) -> dict[str, Any]:
    return {"feedback": [{"requirement_id": str(f["requirement_id"]), "text": str(f["text"])} for f in feedback]}


def build_review_result(
    *,
    verdicts: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    summary: str,
    questions: list[dict[str, Any]],
    feedback: list[dict[str, Any]],
    partial_reason: str | None,
    scenarios: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "teacher": build_teacher_result(
            verdicts=verdicts,
            evidence=evidence,
            summary=summary,
            questions=questions,
            partial_reason=partial_reason,
            scenarios=scenarios,
        ),
        "student": build_student_result(feedback),
    }
