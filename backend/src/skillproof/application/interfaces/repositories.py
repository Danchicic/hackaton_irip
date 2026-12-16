"""Write-side repositories. They return domain entities; reads for screens go through ``*Queries``."""

import uuid
from abc import ABC, abstractmethod
from collections.abc import Sequence
from datetime import datetime

from skillproof.domain.academic.entities import Course, Discipline, Group, Institute, Semester, TeachingLoad
from skillproof.domain.assignments.entities import (
    Assignment,
    AssignmentVersion,
    CheckScenario,
    Question,
    Requirement,
)
from skillproof.domain.common.files import StoredFile
from skillproof.domain.detection.entities import AiDetection
from skillproof.domain.identity.entities import RefreshToken, User
from skillproof.domain.reviews.entities import (
    AgentChat,
    AgentRequest,
    AgentRequestKind,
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
    StageCode,
    Submission,
    SubmissionAttempt,
)


class Repository[T](ABC):
    @abstractmethod
    async def get(self, entity_id: uuid.UUID) -> T | None: ...

    @abstractmethod
    def add(self, entity: T) -> None: ...

    @abstractmethod
    async def delete(self, entity: T) -> None: ...


class UserRepository(Repository[User]):
    @abstractmethod
    async def get_by_login(self, login: str) -> User | None: ...

    @abstractmethod
    async def list_by_group(self, group_id: uuid.UUID) -> Sequence[User]: ...


class RefreshTokenRepository(Repository[RefreshToken]):
    @abstractmethod
    async def get_by_hash(self, token_hash: str) -> RefreshToken | None: ...

    @abstractmethod
    async def revoke_family(self, family_id: uuid.UUID, now: datetime) -> None: ...


class InstituteRepository(Repository[Institute]):
    @abstractmethod
    async def get_by_code(self, code: str) -> Institute | None: ...


class CourseRepository(Repository[Course]):
    @abstractmethod
    async def get_by_number(self, institute_id: uuid.UUID, number: int) -> Course | None: ...


class GroupRepository(Repository[Group]):
    @abstractmethod
    async def get_by_name(self, name: str) -> Group | None: ...


class DisciplineRepository(Repository[Discipline]):
    @abstractmethod
    async def get_by_name(self, name: str) -> Discipline | None: ...


class SemesterRepository(Repository[Semester]):
    @abstractmethod
    async def get_by_name(self, name: str) -> Semester | None: ...

    @abstractmethod
    async def get_current(self) -> Semester | None: ...

    @abstractmethod
    async def clear_current(self) -> None: ...


class TeachingLoadRepository(Repository[TeachingLoad]):
    @abstractmethod
    async def find(
        self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, group_id: uuid.UUID, semester_id: uuid.UUID
    ) -> TeachingLoad | None: ...

    @abstractmethod
    async def exists(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, group_id: uuid.UUID) -> bool: ...

    @abstractmethod
    async def teaches_discipline(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> bool: ...

    @abstractmethod
    async def discipline_ids(self, teacher_id: uuid.UUID) -> list[uuid.UUID]: ...


class FileRepository(Repository[StoredFile]):
    @abstractmethod
    async def list_orphans(self, older_than: datetime, limit: int) -> Sequence[StoredFile]: ...


class AssignmentRepository(Repository[Assignment]):
    @abstractmethod
    async def get_for_teacher(self, assignment_id: uuid.UUID, teacher_id: uuid.UUID) -> Assignment | None:
        """Not deleted and owned by the teacher."""

    @abstractmethod
    async def exists_with_title(self, teacher_id: uuid.UUID, title: str) -> bool:
        """A not deleted assignment of the teacher whose published version has this title."""

    @abstractmethod
    async def find_with_title(self, teacher_id: uuid.UUID, title: str) -> Assignment | None:
        """The oldest not deleted assignment of the teacher with a version of this title."""


class AssignmentVersionRepository(Repository[AssignmentVersion]):
    @abstractmethod
    async def next_number(self, assignment_id: uuid.UUID) -> int: ...

    @abstractmethod
    async def list_by_assignment(self, assignment_id: uuid.UUID) -> Sequence[AssignmentVersion]: ...


class RequirementRepository(Repository[Requirement]):
    @abstractmethod
    async def list_by_version(self, version_id: uuid.UUID) -> Sequence[Requirement]: ...


class QuestionRepository(Repository[Question]):
    @abstractmethod
    async def list_by_version(self, version_id: uuid.UUID) -> Sequence[Question]: ...


class CheckScenarioRepository(Repository[CheckScenario]):
    @abstractmethod
    async def list_by_version(self, version_id: uuid.UUID) -> Sequence[CheckScenario]: ...


class SubmissionRepository(Repository[Submission]):
    @abstractmethod
    async def get_by_student(self, assignment_id: uuid.UUID, student_id: uuid.UUID) -> Submission | None: ...

    @abstractmethod
    async def exists_for_assignment(self, assignment_id: uuid.UUID) -> bool: ...


class AttemptRepository(Repository[SubmissionAttempt]):
    @abstractmethod
    async def next_number(self, submission_id: uuid.UUID) -> int: ...

    @abstractmethod
    async def list_by_submission(self, submission_id: uuid.UUID) -> Sequence[SubmissionAttempt]: ...

    @abstractmethod
    async def get_by_idempotency_key(self, submission_id: uuid.UUID, key: str) -> SubmissionAttempt | None: ...

    @abstractmethod
    async def list_current_for_assignment(self, assignment_id: uuid.UUID) -> Sequence[SubmissionAttempt]: ...


class PipelineRunRepository(Repository[PipelineRun]):
    @abstractmethod
    async def latest_for_attempt(self, attempt_id: uuid.UUID) -> PipelineRun | None: ...

    @abstractmethod
    async def next_number(self, attempt_id: uuid.UUID) -> int: ...


class PipelineStageRepository(Repository[PipelineStage]):
    @abstractmethod
    async def list_by_run(self, run_id: uuid.UUID) -> Sequence[PipelineStage]: ...

    @abstractmethod
    async def get_by_code(self, run_id: uuid.UUID, code: StageCode) -> PipelineStage | None: ...


class SandboxRepository(Repository[Sandbox]):
    @abstractmethod
    async def active_for_attempt(self, attempt_id: uuid.UUID) -> Sandbox | None:
        """Latest sandbox that is not ``stopped``/``failed``."""

    @abstractmethod
    async def latest_for_attempt(self, attempt_id: uuid.UUID) -> Sandbox | None:
        """Latest sandbox of the attempt in any status."""

    @abstractmethod
    async def list_expired(self, now: datetime) -> Sequence[Sandbox]: ...


class ReviewRunRepository(Repository[ReviewRun]):
    @abstractmethod
    async def latest_for_attempt(self, attempt_id: uuid.UUID) -> ReviewRun | None: ...

    @abstractmethod
    async def count_for_attempt(self, attempt_id: uuid.UUID) -> int: ...

    @abstractmethod
    async def list_unfinished(self) -> Sequence[ReviewRun]: ...

    @abstractmethod
    async def has_active(self, attempt_id: uuid.UUID) -> bool: ...


class RequirementResultRepository(Repository[RequirementResult]):
    @abstractmethod
    async def list_by_run(self, review_run_id: uuid.UUID) -> Sequence[RequirementResult]: ...


class IndividualQuestionRepository(Repository[IndividualQuestion]):
    @abstractmethod
    async def list_by_attempt(self, attempt_id: uuid.UUID) -> Sequence[IndividualQuestion]: ...


class FeedbackRepository(Repository[StudentFeedbackItem]):
    @abstractmethod
    async def list_by_attempt(self, attempt_id: uuid.UUID) -> Sequence[StudentFeedbackItem]: ...


class GradeRepository(Repository[Grade]):
    @abstractmethod
    async def get_for_attempt(self, attempt_id: uuid.UUID) -> Grade | None: ...

    @abstractmethod
    async def get_for_attempt_of(self, assignment_id: uuid.UUID, student_id: uuid.UUID) -> Grade | None:
        """Grade of the student's current attempt."""


class SimilarityRepository(Repository[SimilarityResult]):
    @abstractmethod
    async def get_for_attempt(self, attempt_id: uuid.UUID) -> SimilarityResult | None: ...


class AgentChatRepository(Repository[AgentChat]):
    @abstractmethod
    async def get_for_version(self, version_id: uuid.UUID) -> AgentChat | None: ...

    @abstractmethod
    async def get_for_attempt(self, attempt_id: uuid.UUID) -> AgentChat | None: ...


class AgentRequestRepository(Repository[AgentRequest]):
    @abstractmethod
    async def get_by_idempotency_key(self, key: str) -> AgentRequest | None: ...

    @abstractmethod
    async def list_unfinished(self, kind: AgentRequestKind) -> Sequence[AgentRequest]: ...

    @abstractmethod
    async def has_active_for_attempt(self, attempt_id: uuid.UUID) -> bool: ...

    @abstractmethod
    async def active_for_attempt(self, attempt_id: uuid.UUID, kind: AgentRequestKind) -> AgentRequest | None: ...


class AiDetectionRepository(Repository[AiDetection]):
    @abstractmethod
    async def get_for_attempt(self, attempt_id: uuid.UUID, *, lock: bool = False) -> AiDetection | None:
        """``lock`` — ``SELECT … FOR UPDATE`` with a fresh read: claims and result writes are serialized."""

    @abstractmethod
    async def list_due(self, now: datetime, stuck_before: datetime, limit: int) -> Sequence[uuid.UUID]:
        """Attempts whose calculation is due (``pending`` with a past ``next_attempt_at``) or stuck in ``running``."""
