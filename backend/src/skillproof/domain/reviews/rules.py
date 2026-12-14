from skillproof.domain.common.errors import ValidationError
from skillproof.domain.reviews.entities import SimilarityLevel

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
