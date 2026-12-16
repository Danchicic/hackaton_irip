from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.infrastructure.db.repositories import sql


class SqlUnitOfWork(UnitOfWork):
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self.users = sql.SqlUserRepository(session)
        self.refresh_tokens = sql.SqlRefreshTokenRepository(session)
        self.institutes = sql.SqlInstituteRepository(session)
        self.courses = sql.SqlCourseRepository(session)
        self.groups = sql.SqlGroupRepository(session)
        self.disciplines = sql.SqlDisciplineRepository(session)
        self.semesters = sql.SqlSemesterRepository(session)
        self.teaching_loads = sql.SqlTeachingLoadRepository(session)
        self.files = sql.SqlFileRepository(session)
        self.assignments = sql.SqlAssignmentRepository(session)
        self.versions = sql.SqlAssignmentVersionRepository(session)
        self.requirements = sql.SqlRequirementRepository(session)
        self.questions = sql.SqlQuestionRepository(session)
        self.scenarios = sql.SqlCheckScenarioRepository(session)
        self.submissions = sql.SqlSubmissionRepository(session)
        self.attempts = sql.SqlAttemptRepository(session)
        self.pipeline_runs = sql.SqlPipelineRunRepository(session)
        self.pipeline_stages = sql.SqlPipelineStageRepository(session)
        self.sandboxes = sql.SqlSandboxRepository(session)
        self.review_runs = sql.SqlReviewRunRepository(session)
        self.requirement_results = sql.SqlRequirementResultRepository(session)
        self.individual_questions = sql.SqlIndividualQuestionRepository(session)
        self.feedback = sql.SqlFeedbackRepository(session)
        self.grades = sql.SqlGradeRepository(session)
        self.similarity = sql.SqlSimilarityRepository(session)
        self.agent_chats = sql.SqlAgentChatRepository(session)
        self.agent_requests = sql.SqlAgentRequestRepository(session)
        self.ai_detections = sql.SqlAiDetectionRepository(session)

    async def lock(self, name: str) -> None:
        # transaction-scoped advisory lock: released by commit or rollback
        await self._session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))"), {"name": name})

    async def flush(self) -> None:
        await self._session.flush()

    async def commit(self) -> None:
        await self._session.commit()

    async def rollback(self) -> None:
        await self._session.rollback()
