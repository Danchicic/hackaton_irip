from skillproof.domain.common.errors import ValidationError
from skillproof.domain.reviews.entities import RunStatus, SimilarityLevel

MIN_GRADE = 1
MAX_GRADE = 5


def similarity_level(score: float, moderate_threshold: float, high_threshold: float) -> SimilarityLevel:
    if score >= high_threshold:
        return SimilarityLevel.HIGH
    if score >= moderate_threshold:
        return SimilarityLevel.MODERATE
    return SimilarityLevel.LOW


def validate_grade(value: int) -> None:
    if not MIN_GRADE <= value <= MAX_GRADE:
        raise ValidationError("grade.value.out_of_range", "Оценка от 1 до 5", {"value": "out_of_range"})


AUTOCHECK_FAILED_NOTICE = (
    "Автопроверка не выполнена из-за технического сбоя. Это не замечание к вашей работе, исправлять ничего "
    "не нужно: преподаватель перезапустит проверку или оценит работу на защите."
)
AUTOCHECK_PARTIAL_NOTICE = (
    "Часть требований не удалось проверить автоматически из-за технического сбоя. Это не замечание к вашей "
    "работе: эти требования преподаватель проверит сам."
)


def autocheck_notice(review_status: RunStatus | None, not_checked: int, *, auto_feedback: bool) -> str | None:
    """What the student is told about a technical problem of the automatic check (story 2).

    A failure of the model, the agent service or a tool is never a remark about the work: the student gets a
    plain state and the next step instead. Unchecked requirements are mentioned only with automatic feedback;
    in the manual mode the teacher decides what the student sees.
    """
    if review_status is RunStatus.FAILED:
        return AUTOCHECK_FAILED_NOTICE
    if auto_feedback and review_status in {RunStatus.COMPLETED, RunStatus.PARTIAL} and not_checked > 0:
        return AUTOCHECK_PARTIAL_NOTICE
    return None
