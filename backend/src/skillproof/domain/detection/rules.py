"""Rules of the AI-generation probability that do not depend on I/O."""

import math
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from skillproof.domain.assignments.entities import SubmissionFormat
from skillproof.domain.detection.entities import AiDetection, AiDetectionKind, AiDetectionStatus


class InvalidProbabilityError(ValueError):
    """The detector returned something that is not a finite number in [0, 1]."""


def validate_probability(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise InvalidProbabilityError("probability is not a number")
    number = float(value)
    if not math.isfinite(number) or number < 0.0 or number > 1.0:
        raise InvalidProbabilityError("probability is out of [0, 1]")
    return number


def to_percent(probability: object) -> int:
    """Percent shown to the teacher: ``probability × 100`` rounded half up, computed once on the server.

    The decimal value of the shortest representation of the float is used (``0.285`` → 29), so the
    binary error of ``0.285 * 100 == 28.499…`` does not move a half down.
    """
    number = validate_probability(probability)
    return int((Decimal(repr(number)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def kind_for(submission_format: SubmissionFormat) -> AiDetectionKind | None:
    if submission_format is SubmissionFormat.GITHUB:
        return AiDetectionKind.CODE
    if submission_format is SubmissionFormat.FILE:
        return AiDetectionKind.TEXT
    return None  # ZIP from disk: the detector is not run (out of scope of the spec)


def retry_delay(attempts: int, base_s: int, cap_s: int = 600) -> timedelta:
    """Exponential backoff after the ``attempts``-th failed try: base, 2×base, 4×base … capped."""
    return timedelta(seconds=min(cap_s, base_s * 2 ** max(0, attempts - 1)))


def can_claim(detection: AiDetection, now: datetime, lease: timedelta) -> bool:
    """A worker may start the calculation: it is due, or a previous worker died holding it."""
    if detection.status is AiDetectionStatus.PENDING:
        return detection.next_attempt_at is not None and detection.next_attempt_at <= now
    if detection.status is AiDetectionStatus.RUNNING:
        return detection.started_at is None or detection.started_at + lease <= now
    return False


def reset_for_input(detection: AiDetection, now: datetime) -> None:
    """New input (snapshot saved, redeploy, teacher's re-run): forget the old result and start over.

    ``generation`` changes, so a calculation still running on the previous input cannot write its result.
    """
    detection.generation += 1
    detection.status = AiDetectionStatus.PENDING
    detection.next_attempt_at = now
    detection.attempts = 0
    detection.started_at = None
    detection.probability = None
    detection.percent = None
    detection.reason = None


def finish_without_percent(
    detection: AiDetection, status: AiDetectionStatus, reason: str | None, now: datetime
) -> None:
    assert not status.has_percent
    assert not status.is_active
    detection.status = status
    detection.probability = None
    detection.percent = None
    detection.reason = reason
    detection.next_attempt_at = None
    detection.checked_at = now


def finish_with_probability(
    detection: AiDetection, probability: object, *, partial_reason: str | None, now: datetime
) -> None:
    """Store the raw probability and the percent derived from it; a limited coverage makes it ``partial``."""
    detection.probability = validate_probability(probability)
    detection.percent = to_percent(detection.probability)
    detection.status = AiDetectionStatus.PARTIAL if partial_reason else AiDetectionStatus.DONE
    detection.reason = partial_reason
    detection.next_attempt_at = None
    detection.checked_at = now
