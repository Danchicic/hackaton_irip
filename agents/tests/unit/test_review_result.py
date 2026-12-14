import json

from skillproof_agents.application.reviews.result import build_review_result, contains_code, feedback_violations
from skillproof_agents.domain.review import RequirementStatus, RequirementVerdict, enforce_evidence


def test_student_part_never_contains_teacher_material() -> None:
    result = build_review_result(
        verdicts=[{"requirement_id": "r1", "status": "failed", "explanation": "x", "evidence_ids": ["e1"]}],
        evidence=[{"id": "e1", "kind": "http", "ref": "POST /register → 201", "excerpt": "…", "run_id": "r"}],
        summary="SECRET TEACHER SUMMARY",
        questions=[{"text": "Q", "basis": "B", "reference_answer": "REFERENCE ANSWER"}],
        feedback=[{"requirement_id": "r1", "text": "Проверьте обработчик регистрации."}],
        partial_reason=None,
    )
    student = json.dumps(result["student"], ensure_ascii=False)
    assert set(result["student"]) == {"feedback"}
    assert "SECRET TEACHER SUMMARY" not in student and "REFERENCE ANSWER" not in student and "e1" not in student
    assert result["teacher"]["requirements_passed"] == 0
    assert result["teacher"]["individual_questions"][0]["reference_answer"] == "REFERENCE ANSWER"


def test_passed_without_evidence_becomes_not_checked_and_foreign_ids_dropped() -> None:
    verdict = RequirementVerdict("r1", RequirementStatus.PASSED, "ok", ["foreign"])
    enforced = enforce_evidence(verdict, {"mine"})
    assert enforced.status is RequirementStatus.NOT_CHECKED
    assert enforced.evidence_ids == []


def test_feedback_validation_rejects_code_and_reference_answers() -> None:
    assert contains_code("Исправьте так:\n```python\nreturn user\n```")
    assert not contains_code("Проверьте обработчик регистрации (файл app/main.py).")
    reference = "Студент указывает обработчик или модуль и объясняет логику приводящую к результату"
    errors = feedback_violations(
        [{"requirement_id": "r1", "text": f"Подсказка: {reference}"}, {"requirement_id": "zz", "text": "ok"}],
        {"r1"},
        [reference],
    )
    assert any("эталонный" in e for e in errors)
    assert any("неизвестное требование" in e for e in errors)
