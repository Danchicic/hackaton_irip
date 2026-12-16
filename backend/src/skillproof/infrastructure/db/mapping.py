"""Explicit imperative mapping of write-side domain dataclasses onto the tables (no relationships)."""

import sqlalchemy as sa
from sqlalchemy.orm import registry

from skillproof.domain.academic.entities import Course, Discipline, Group, Institute, Semester, TeachingLoad
from skillproof.domain.assignments.entities import Assignment, AssignmentVersion, CheckScenario, Question, Requirement
from skillproof.domain.common.files import StoredFile
from skillproof.domain.detection.entities import AiDetection
from skillproof.domain.identity.entities import RefreshToken, User
from skillproof.domain.reviews.entities import (
    AgentChat,
    AgentRequest,
    Grade,
    IndividualQuestion,
    RequirementResult,
    ReviewRun,
    SimilarityResult,
    StudentFeedbackItem,
)
from skillproof.domain.submissions.entities import (
    PipelineRun,
    PipelineStage,
    Sandbox,
    Submission,
    SubmissionAttempt,
)
from skillproof.infrastructure.db import tables as t

mapper_registry = registry(metadata=t.metadata)

_MAPPING: list[tuple[type, sa.Table]] = [
    (Institute, t.institutes),
    (Course, t.courses),
    (Group, t.groups),
    (Discipline, t.disciplines),
    (Semester, t.semesters),
    (TeachingLoad, t.teaching_loads),
    (User, t.users),
    (RefreshToken, t.refresh_tokens),
    (StoredFile, t.files),
    (Assignment, t.assignments),
    (AssignmentVersion, t.assignment_versions),
    (Requirement, t.requirements),
    (Question, t.questions),
    (CheckScenario, t.check_scenarios),
    (Submission, t.submissions),
    (SubmissionAttempt, t.submission_attempts),
    (PipelineRun, t.pipeline_runs),
    (PipelineStage, t.pipeline_stages),
    (Sandbox, t.sandboxes),
    (AgentChat, t.agent_chats),
    (AgentRequest, t.agent_requests),
    (ReviewRun, t.review_runs),
    (RequirementResult, t.requirement_results),
    (IndividualQuestion, t.individual_questions),
    (StudentFeedbackItem, t.student_feedback_items),
    (Grade, t.grades),
    (SimilarityResult, t.similarity_results),
    (AiDetection, t.ai_detections),
]
_mapped = False


def map_entities() -> None:
    """Idempotent: call once at startup of every process (API, worker, CLI, migrations)."""
    global _mapped
    if _mapped:
        return
    for entity, table in _MAPPING:
        mapper_registry.map_imperatively(entity, table)
    _mapped = True
