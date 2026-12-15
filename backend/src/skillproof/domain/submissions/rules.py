"""Submission rules: deadlines, repository URLs, student-facing statuses (section 4.4)."""

import re
from datetime import datetime

from skillproof.domain.common.errors import ConflictError, ValidationError
from skillproof.domain.submissions.entities import AttemptStatus, StudentWorkStatus

_GITHUB_URL = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/"
    r"(?P<repo>[A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$"
)


def normalize_github_url(raw: str) -> tuple[str, str, str]:
    """Return ``(canonical_url, owner, repo)`` or raise ``submission.repo_url.invalid``."""
    match = _GITHUB_URL.match(raw.strip())
    if match is None:
        raise ValidationError(
            "submission.repo_url.invalid",
            "Нужна ссылка на репозиторий github.com вида https://github.com/<владелец>/<репозиторий>",
            {"repo_url": "invalid"},
        )
    owner, repo = match.group("owner"), match.group("repo")
    return f"https://github.com/{owner}/{repo}", owner, repo


def ensure_can_submit(deadline_at: datetime, now: datetime, has_submission: bool) -> None:
    """First attempt only before the deadline; resubmission is allowed afterwards (section 4.4)."""
    if now > deadline_at and not has_submission:
        raise ConflictError("submission.deadline_passed", "Срок сдачи прошёл")


def can_submit(deadline_at: datetime, now: datetime, has_submission: bool) -> bool:
    return now <= deadline_at or has_submission


def student_status(attempt_status: AttemptStatus | None, graded: bool) -> StudentWorkStatus:
    if attempt_status is None:
        return StudentWorkStatus.NOT_SUBMITTED
    if attempt_status is AttemptStatus.DEPLOYING:
        return StudentWorkStatus.DEPLOYING
    if attempt_status is AttemptStatus.DEPLOY_FAILED:
        return StudentWorkStatus.DEPLOY_FAILED
    if graded:
        return StudentWorkStatus.GRADED
    if attempt_status is AttemptStatus.REVIEWED:
        return StudentWorkStatus.CHECKED
    return StudentWorkStatus.REVIEWING
