import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from skillproof.domain.assignments import rules as assignment_rules
from skillproof.domain.assignments.entities import (
    AssignmentStatus,
    AssignmentVersion,
    LockableField,
    Question,
    QuestionKind,
    Requirement,
    SubmissionFormat,
    VersionStatus,
)
from skillproof.domain.common.errors import ConflictError, ValidationError
from skillproof.domain.reviews.entities import SimilarityLevel
from skillproof.domain.reviews.rules import similarity_level, validate_grade
from skillproof.domain.submissions import rules as submission_rules
from skillproof.domain.submissions.entities import AttemptStatus, StudentWorkStatus

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


def _version(**kw: object) -> AssignmentVersion:
    data: dict[str, object] = {
        "assignment_id": uuid.uuid4(),
        "number": 1,
        "title": "Лабораторная №3",
        "deadline_at": NOW + timedelta(days=6),
        "submission_format": SubmissionFormat.GITHUB,
    } | kw
    return AssignmentVersion(**data)  # type: ignore[arg-type]


def _requirement(version: AssignmentVersion) -> Requirement:
    return Requirement(version_id=version.id, position=1, text="README с инструкцией запуска")


def test_deadline_is_end_of_day_in_app_timezone() -> None:
    deadline = assignment_rules.deadline_from_date(date(2026, 12, 18), "Europe/Moscow")
    assert deadline == datetime(2026, 12, 18, 20, 59, 59, tzinfo=UTC)
    assert assignment_rules.deadline_date_of(deadline, "Europe/Moscow") == date(2026, 12, 18)


def test_publish_requires_requirements() -> None:
    version = _version()
    with pytest.raises(ValidationError) as exc:
        assignment_rules.ensure_publishable(version, [], [], NOW)
    assert exc.value.code == "assignment.publish.no_requirements"


def test_publish_rejects_past_deadline_and_non_draft() -> None:
    past = _version(deadline_at=NOW - timedelta(minutes=1))
    with pytest.raises(ValidationError) as exc:
        assignment_rules.ensure_publishable(past, [_requirement(past)], [], NOW)
    assert exc.value.code == "assignment.publish.deadline_passed"
    published = _version(status=VersionStatus.PUBLISHED)
    with pytest.raises(ConflictError):
        assignment_rules.ensure_publishable(published, [_requirement(published)], [], NOW)


def test_publish_validates_closed_questions() -> None:
    version = _version()
    bad = Question(version_id=version.id, kind=QuestionKind.CLOSED, position=1, text="Код ответа?", options=["200"])
    with pytest.raises(ValidationError):
        assignment_rules.ensure_publishable(version, [_requirement(version)], [bad], NOW)
    good = Question(
        version_id=version.id,
        kind=QuestionKind.CLOSED,
        position=1,
        text="Код ответа?",
        options=["200", "201"],
        correct_option=1,
    )
    assignment_rules.ensure_publishable(version, [_requirement(version)], [good], NOW)


def test_fields_lock_after_first_submission() -> None:
    assert assignment_rules.locked_fields(False) == []
    assignment_rules.ensure_not_locked({LockableField.GROUP}, has_submissions=False)
    with pytest.raises(ConflictError) as exc:
        assignment_rules.ensure_not_locked({LockableField.GROUP}, has_submissions=True)
    assert exc.value.code == "assignment.edit.locked_field"


@pytest.mark.parametrize(
    ("deadline_delta", "submitted", "graded", "expected"),
    [
        (timedelta(days=1), 18, 6, AssignmentStatus.OPEN),
        (timedelta(days=-1), 24, 10, AssignmentStatus.REVIEWING),
        (timedelta(days=-1), 24, 24, AssignmentStatus.DONE),
        (timedelta(days=-1), 0, 0, AssignmentStatus.DONE),
    ],
)
def test_assignment_status(deadline_delta: timedelta, submitted: int, graded: int, expected: AssignmentStatus) -> None:
    assert assignment_rules.compute_status(NOW + deadline_delta, NOW, submitted, graded) is expected


@pytest.mark.parametrize(
    "raw",
    [
        "https://github.com/d-alekseev/notes-api",
        "github.com/d-alekseev/notes-api",
        "https://github.com/d-alekseev/notes-api.git",
        "https://github.com/d-alekseev/notes-api/",
    ],
)
def test_github_url_is_normalized(raw: str) -> None:
    url, owner, repo = submission_rules.normalize_github_url(raw)
    assert (url, owner, repo) == ("https://github.com/d-alekseev/notes-api", "d-alekseev", "notes-api")


@pytest.mark.parametrize(
    "raw", ["https://gitlab.com/a/b", "github.com/onlyowner", "not a url", "https://github.com/a/b;rm"]
)
def test_github_url_rejects_other_hosts_and_garbage(raw: str) -> None:
    with pytest.raises(ValidationError) as exc:
        submission_rules.normalize_github_url(raw)
    assert exc.value.code == "submission.repo_url.invalid"


def test_submission_after_deadline_only_as_resubmission() -> None:
    deadline = NOW - timedelta(hours=1)
    with pytest.raises(ConflictError) as exc:
        submission_rules.ensure_can_submit(deadline, NOW, has_submission=False)
    assert exc.value.code == "submission.deadline_passed"
    submission_rules.ensure_can_submit(deadline, NOW, has_submission=True)


def test_student_status() -> None:
    assert submission_rules.student_status(None, False) is StudentWorkStatus.NOT_SUBMITTED
    assert submission_rules.student_status(AttemptStatus.DEPLOY_FAILED, False) is StudentWorkStatus.DEPLOY_FAILED
    assert submission_rules.student_status(AttemptStatus.REVIEWING, False) is StudentWorkStatus.REVIEWING
    assert submission_rules.student_status(AttemptStatus.REVIEWED, False) is StudentWorkStatus.CHECKED
    assert submission_rules.student_status(AttemptStatus.REVIEWED, True) is StudentWorkStatus.GRADED


def test_similarity_levels_and_grade_range() -> None:
    assert similarity_level(0.12, 0.3, 0.5) is SimilarityLevel.LOW
    assert similarity_level(0.34, 0.3, 0.5) is SimilarityLevel.MODERATE
    assert similarity_level(0.61, 0.3, 0.5) is SimilarityLevel.HIGH
    validate_grade(5)
    with pytest.raises(ValidationError):
        validate_grade(6)


def test_manual_edit_drops_only_the_stale_profile_note() -> None:
    from skillproof.domain.assignments.rules import without_stale_profile_note

    sources = [
        {
            "kind": "profile",
            "label": "Ваш подход, подтверждённый в 2 заданиях: сверять состав. Здесь: из-за дубликата",
            "ref": "preference:abc@3",
        },
        {"kind": "methodology", "label": "metodichka.pdf", "ref": "п. 3"},
    ]
    result = without_stale_profile_note(sources)
    assert result[0] == {
        "kind": "profile",
        "label": "Ваш подход, подтверждённый в 2 заданиях: сверять состав.",
        "ref": "preference:abc@3",
    }
    assert result[1] == sources[1]
    assert without_stale_profile_note(result) == result
