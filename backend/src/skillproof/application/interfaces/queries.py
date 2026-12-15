"""Read services for screens. Implementations build SQL with aggregates and return DTOs."""

import uuid
from abc import ABC, abstractmethod

from skillproof.application.dto.assignments import (
    AssignmentDraftDTO,
    AssignmentListFilter,
    ScenarioDTO,
    TeacherAssignmentDetail,
    TeacherAssignmentPage,
    TeacherFilters,
    TeachingLoadDTO,
)
from skillproof.application.dto.identity import MeDTO
from skillproof.application.dto.submissions import (
    AttemptHistoryItem,
    FeedbackItemDTO,
    IndividualQuestionsDTO,
    SimilarityReportDTO,
    StudentAssignmentDTO,
    StudentDisciplineAssignments,
    StudentDisciplineCard,
    StudentSubmissionDTO,
    SubmissionRowsPage,
    SubmissionSortSpec,
    TeacherQuestion,
    TeacherSubmissionDetail,
)
from skillproof.domain.identity.entities import Role


class IdentityQueries(ABC):
    @abstractmethod
    async def me(self, user_id: uuid.UUID) -> MeDTO: ...


class TeacherAssignmentQueries(ABC):
    @abstractmethod
    async def list_assignments(self, flt: AssignmentListFilter) -> TeacherAssignmentPage: ...

    @abstractmethod
    async def filters(self, teacher_id: uuid.UUID) -> TeacherFilters: ...

    @abstractmethod
    async def teaching_load(self, teacher_id: uuid.UUID) -> TeachingLoadDTO: ...

    @abstractmethod
    async def draft(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> AssignmentDraftDTO: ...

    @abstractmethod
    async def detail(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> TeacherAssignmentDetail: ...

    @abstractmethod
    async def submissions(
        self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, sort: SubmissionSortSpec
    ) -> SubmissionRowsPage: ...

    @abstractmethod
    async def scenarios(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> list[ScenarioDTO]: ...

    @abstractmethod
    async def similarity(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> SimilarityReportDTO: ...


class TeacherSubmissionQueries(ABC):
    @abstractmethod
    async def detail(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> TeacherSubmissionDetail: ...

    @abstractmethod
    async def attempts(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> list[AttemptHistoryItem]: ...

    @abstractmethod
    async def questions(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> list[TeacherQuestion]: ...

    @abstractmethod
    async def individual_questions(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> IndividualQuestionsDTO: ...

    @abstractmethod
    async def feedback(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> list[FeedbackItemDTO]: ...


class StudentQueries(ABC):
    @abstractmethod
    async def disciplines(self, student_id: uuid.UUID) -> list[StudentDisciplineCard]: ...

    @abstractmethod
    async def discipline_assignments(
        self, student_id: uuid.UUID, discipline_id: uuid.UUID
    ) -> StudentDisciplineAssignments: ...

    @abstractmethod
    async def assignment(self, student_id: uuid.UUID, assignment_id: uuid.UUID) -> StudentAssignmentDTO: ...

    @abstractmethod
    async def submission(self, student_id: uuid.UUID, assignment_id: uuid.UUID) -> StudentSubmissionDTO: ...


class FileAccessQueries(ABC):
    @abstractmethod
    async def can_download(self, file_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Uploader, teacher of the related assignment, or student owner/group member (methodology)."""


class ChannelAccessQueries(ABC):
    """WebSocket subscription rights (section 6)."""

    @abstractmethod
    async def can_subscribe(self, user_id: uuid.UUID, role: Role, kind: str, object_id: uuid.UUID) -> bool: ...
