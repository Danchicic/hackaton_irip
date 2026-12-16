from abc import ABC, abstractmethod

from skillproof.application.interfaces import repositories as r


class UnitOfWork(ABC):
    """One transaction per use case. Background tasks are enqueued after ``commit``."""

    users: r.UserRepository
    refresh_tokens: r.RefreshTokenRepository
    institutes: r.InstituteRepository
    courses: r.CourseRepository
    groups: r.GroupRepository
    disciplines: r.DisciplineRepository
    semesters: r.SemesterRepository
    teaching_loads: r.TeachingLoadRepository
    files: r.FileRepository
    assignments: r.AssignmentRepository
    versions: r.AssignmentVersionRepository
    requirements: r.RequirementRepository
    questions: r.QuestionRepository
    scenarios: r.CheckScenarioRepository
    submissions: r.SubmissionRepository
    attempts: r.AttemptRepository
    pipeline_runs: r.PipelineRunRepository
    pipeline_stages: r.PipelineStageRepository
    sandboxes: r.SandboxRepository
    review_runs: r.ReviewRunRepository
    requirement_results: r.RequirementResultRepository
    individual_questions: r.IndividualQuestionRepository
    feedback: r.FeedbackRepository
    grades: r.GradeRepository
    similarity: r.SimilarityRepository
    agent_chats: r.AgentChatRepository
    agent_requests: r.AgentRequestRepository
    ai_detections: r.AiDetectionRepository

    @abstractmethod
    async def lock(self, name: str) -> None:
        """Serialize concurrent use cases on ``name`` until the end of the transaction.

        Repeated clicks and retries of one operation run one after another, so the second one sees what the
        first one committed instead of creating a hidden duplicate.
        """

    @abstractmethod
    async def flush(self) -> None: ...

    @abstractmethod
    async def commit(self) -> None: ...

    @abstractmethod
    async def rollback(self) -> None: ...
