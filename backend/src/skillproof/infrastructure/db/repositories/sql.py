import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import exists, func, not_, or_, select, update

from skillproof.application.interfaces import repositories as r
from skillproof.domain.academic.entities import Course, Discipline, Group, Institute, Semester, TeachingLoad
from skillproof.domain.assignments.entities import Assignment, AssignmentVersion, CheckScenario, Question, Requirement
from skillproof.domain.common.files import StoredFile
from skillproof.domain.detection.entities import AiDetection, AiDetectionStatus
from skillproof.domain.identity.entities import RefreshToken, User
from skillproof.domain.reviews.entities import (
    AgentChat,
    AgentRequest,
    AgentRequestKind,
    Grade,
    IndividualQuestion,
    RequirementResult,
    ReviewRun,
    RunStatus,
    SimilarityResult,
    StudentFeedbackItem,
)
from skillproof.domain.submissions.entities import (
    PipelineRun,
    PipelineStage,
    Sandbox,
    SandboxStatus,
    StageCode,
    Submission,
    SubmissionAttempt,
)
from skillproof.infrastructure.db import tables as t
from skillproof.infrastructure.db.repositories.base import SqlRepository

ACTIVE_RUN = [RunStatus.QUEUED, RunStatus.RUNNING]


class SqlUserRepository(SqlRepository[User], r.UserRepository):
    entity = User

    async def get_by_login(self, login: str) -> User | None:
        return await self._one(self._select().where(t.users.c.login == login))

    async def list_by_group(self, group_id: uuid.UUID) -> Sequence[User]:
        return await self._all(self._select().where(t.users.c.group_id == group_id).order_by(t.users.c.full_name))


class SqlRefreshTokenRepository(SqlRepository[RefreshToken], r.RefreshTokenRepository):
    entity = RefreshToken

    async def get_by_hash(self, token_hash: str) -> RefreshToken | None:
        return await self._one(self._select().where(t.refresh_tokens.c.token_hash == token_hash))

    async def revoke_family(self, family_id: uuid.UUID, now: datetime) -> None:
        await self._session.execute(
            update(t.refresh_tokens)
            .where(t.refresh_tokens.c.family_id == family_id, t.refresh_tokens.c.revoked_at.is_(None))
            .values(revoked_at=now)
            .execution_options(synchronize_session="fetch")
        )


class SqlInstituteRepository(SqlRepository[Institute], r.InstituteRepository):
    entity = Institute

    async def get_by_code(self, code: str) -> Institute | None:
        return await self._one(self._select().where(t.institutes.c.code == code))


class SqlCourseRepository(SqlRepository[Course], r.CourseRepository):
    entity = Course

    async def get_by_number(self, institute_id: uuid.UUID, number: int) -> Course | None:
        return await self._one(
            self._select().where(t.courses.c.institute_id == institute_id, t.courses.c.number == number)
        )


class SqlGroupRepository(SqlRepository[Group], r.GroupRepository):
    entity = Group

    async def get_by_name(self, name: str) -> Group | None:
        return await self._one(self._select().where(t.groups.c.name == name))


class SqlDisciplineRepository(SqlRepository[Discipline], r.DisciplineRepository):
    entity = Discipline

    async def get_by_name(self, name: str) -> Discipline | None:
        return await self._one(self._select().where(t.disciplines.c.name == name))


class SqlSemesterRepository(SqlRepository[Semester], r.SemesterRepository):
    entity = Semester

    async def get_by_name(self, name: str) -> Semester | None:
        return await self._one(self._select().where(t.semesters.c.name == name))

    async def get_current(self) -> Semester | None:
        return await self._one(self._select().where(t.semesters.c.is_current.is_(True)))

    async def clear_current(self) -> None:
        await self._session.execute(
            update(t.semesters).values(is_current=False).execution_options(synchronize_session="fetch")
        )


class SqlTeachingLoadRepository(SqlRepository[TeachingLoad], r.TeachingLoadRepository):
    entity = TeachingLoad

    async def find(
        self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, group_id: uuid.UUID, semester_id: uuid.UUID
    ) -> TeachingLoad | None:
        c = t.teaching_loads.c
        return await self._one(
            self._select().where(
                c.teacher_id == teacher_id,
                c.discipline_id == discipline_id,
                c.group_id == group_id,
                c.semester_id == semester_id,
            )
        )

    async def exists(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, group_id: uuid.UUID) -> bool:
        c = t.teaching_loads.c
        stmt = select(
            exists().where(c.teacher_id == teacher_id, c.discipline_id == discipline_id, c.group_id == group_id)
        )
        return bool(await self._session.scalar(stmt))

    async def teaches_discipline(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> bool:
        c = t.teaching_loads.c
        return bool(
            await self._session.scalar(
                select(exists().where(c.teacher_id == teacher_id, c.discipline_id == discipline_id))
            )
        )

    async def discipline_ids(self, teacher_id: uuid.UUID) -> list[uuid.UUID]:
        c = t.teaching_loads.c
        rows = await self._session.scalars(
            select(c.discipline_id).where(c.teacher_id == teacher_id).distinct().order_by(c.discipline_id)
        )
        return list(rows)


class SqlFileRepository(SqlRepository[StoredFile], r.FileRepository):
    entity = StoredFile

    async def list_orphans(self, older_than: datetime, limit: int) -> Sequence[StoredFile]:
        f = t.files.c
        referenced = or_(
            exists().where(t.assignment_versions.c.methodology_file_id == f.id),
            exists().where(t.assignment_versions.c.template_file_id == f.id),
            exists().where(t.submission_attempts.c.file_id == f.id),
            exists().where(t.submission_attempts.c.archive_file_id == f.id),
            exists().where(t.pipeline_stages.c.log_file_id == f.id),
        )
        return await self._all(self._select().where(f.created_at < older_than, not_(referenced)).limit(limit))


class SqlAssignmentRepository(SqlRepository[Assignment], r.AssignmentRepository):
    entity = Assignment

    async def get_for_teacher(self, assignment_id: uuid.UUID, teacher_id: uuid.UUID) -> Assignment | None:
        c = t.assignments.c
        return await self._one(
            self._select().where(c.id == assignment_id, c.teacher_id == teacher_id, c.deleted_at.is_(None))
        )

    async def exists_with_title(self, teacher_id: uuid.UUID, title: str) -> bool:
        a, v = t.assignments.c, t.assignment_versions.c
        stmt = select(
            exists(
                select(a.id)
                .join(t.assignment_versions, v.assignment_id == a.id)
                .where(a.teacher_id == teacher_id, a.deleted_at.is_(None), v.title == title)
            )
        )
        return bool(await self._session.scalar(stmt))

    async def find_with_title(self, teacher_id: uuid.UUID, title: str) -> Assignment | None:
        a, v = t.assignments.c, t.assignment_versions.c
        assignment_id = await self._session.scalar(
            select(a.id)
            .join(t.assignment_versions, v.assignment_id == a.id)
            .where(a.teacher_id == teacher_id, a.deleted_at.is_(None), v.title == title)
            .order_by(a.created_at)
            .limit(1)
        )
        return await self.get(assignment_id) if assignment_id else None


class SqlAssignmentVersionRepository(SqlRepository[AssignmentVersion], r.AssignmentVersionRepository):
    entity = AssignmentVersion

    async def next_number(self, assignment_id: uuid.UUID) -> int:
        c = t.assignment_versions.c
        current = await self._session.scalar(select(func.max(c.number)).where(c.assignment_id == assignment_id))
        return int(current or 0) + 1

    async def list_by_assignment(self, assignment_id: uuid.UUID) -> Sequence[AssignmentVersion]:
        c = t.assignment_versions.c
        return await self._all(self._select().where(c.assignment_id == assignment_id).order_by(c.number))


class SqlRequirementRepository(SqlRepository[Requirement], r.RequirementRepository):
    entity = Requirement

    async def list_by_version(self, version_id: uuid.UUID) -> Sequence[Requirement]:
        c = t.requirements.c
        return await self._all(self._select().where(c.version_id == version_id).order_by(c.position, c.id))


class SqlQuestionRepository(SqlRepository[Question], r.QuestionRepository):
    entity = Question

    async def list_by_version(self, version_id: uuid.UUID) -> Sequence[Question]:
        c = t.questions.c
        return await self._all(self._select().where(c.version_id == version_id).order_by(c.kind, c.position, c.id))


class SqlCheckScenarioRepository(SqlRepository[CheckScenario], r.CheckScenarioRepository):
    entity = CheckScenario

    async def list_by_version(self, version_id: uuid.UUID) -> Sequence[CheckScenario]:
        c = t.check_scenarios.c
        return await self._all(self._select().where(c.version_id == version_id).order_by(c.created_at))


class SqlSubmissionRepository(SqlRepository[Submission], r.SubmissionRepository):
    entity = Submission

    async def get_by_student(self, assignment_id: uuid.UUID, student_id: uuid.UUID) -> Submission | None:
        c = t.submissions.c
        return await self._one(self._select().where(c.assignment_id == assignment_id, c.student_id == student_id))

    async def exists_for_assignment(self, assignment_id: uuid.UUID) -> bool:
        c = t.submissions.c
        stmt = select(exists().where(c.assignment_id == assignment_id, c.current_attempt_id.is_not(None)))
        return bool(await self._session.scalar(stmt))


class SqlAttemptRepository(SqlRepository[SubmissionAttempt], r.AttemptRepository):
    entity = SubmissionAttempt

    async def next_number(self, submission_id: uuid.UUID) -> int:
        c = t.submission_attempts.c
        current = await self._session.scalar(select(func.max(c.number)).where(c.submission_id == submission_id))
        return int(current or 0) + 1

    async def list_by_submission(self, submission_id: uuid.UUID) -> Sequence[SubmissionAttempt]:
        c = t.submission_attempts.c
        return await self._all(self._select().where(c.submission_id == submission_id).order_by(c.number))

    async def get_by_idempotency_key(self, submission_id: uuid.UUID, key: str) -> SubmissionAttempt | None:
        c = t.submission_attempts.c
        return await self._one(self._select().where(c.submission_id == submission_id, c.idempotency_key == key))

    async def list_current_for_assignment(self, assignment_id: uuid.UUID) -> Sequence[SubmissionAttempt]:
        s = t.submissions.c
        return await self._all(
            self._select()
            .join(t.submissions, t.submissions.c.current_attempt_id == t.submission_attempts.c.id)
            .where(s.assignment_id == assignment_id)
        )


class SqlPipelineRunRepository(SqlRepository[PipelineRun], r.PipelineRunRepository):
    entity = PipelineRun

    async def latest_for_attempt(self, attempt_id: uuid.UUID) -> PipelineRun | None:
        c = t.pipeline_runs.c
        return await self._one(self._select().where(c.attempt_id == attempt_id).order_by(c.number.desc()))

    async def next_number(self, attempt_id: uuid.UUID) -> int:
        c = t.pipeline_runs.c
        current = await self._session.scalar(select(func.max(c.number)).where(c.attempt_id == attempt_id))
        return int(current or 0) + 1


class SqlPipelineStageRepository(SqlRepository[PipelineStage], r.PipelineStageRepository):
    entity = PipelineStage

    async def list_by_run(self, run_id: uuid.UUID) -> Sequence[PipelineStage]:
        c = t.pipeline_stages.c
        return await self._all(self._select().where(c.run_id == run_id).order_by(c.position))

    async def get_by_code(self, run_id: uuid.UUID, code: StageCode) -> PipelineStage | None:
        c = t.pipeline_stages.c
        return await self._one(self._select().where(c.run_id == run_id, c.code == code))


class SqlSandboxRepository(SqlRepository[Sandbox], r.SandboxRepository):
    entity = Sandbox

    async def active_for_attempt(self, attempt_id: uuid.UUID) -> Sandbox | None:
        c = t.sandboxes.c
        return await self._one(
            self._select()
            .where(c.attempt_id == attempt_id, c.status.not_in([SandboxStatus.STOPPED, SandboxStatus.FAILED]))
            .order_by(c.created_at.desc())
        )

    async def latest_for_attempt(self, attempt_id: uuid.UUID) -> Sandbox | None:
        c = t.sandboxes.c
        return await self._one(self._select().where(c.attempt_id == attempt_id).order_by(c.created_at.desc()))

    async def list_expired(self, now: datetime) -> Sequence[Sandbox]:
        c = t.sandboxes.c
        return await self._all(
            self._select().where(
                c.expires_at < now,
                c.status.in_([SandboxStatus.READY, SandboxStatus.DEPLOYED, SandboxStatus.PROVISIONING]),
            )
        )


class SqlReviewRunRepository(SqlRepository[ReviewRun], r.ReviewRunRepository):
    entity = ReviewRun

    async def latest_for_attempt(self, attempt_id: uuid.UUID) -> ReviewRun | None:
        c = t.review_runs.c
        return await self._one(self._select().where(c.attempt_id == attempt_id).order_by(c.number.desc()))

    async def count_for_attempt(self, attempt_id: uuid.UUID) -> int:
        c = t.review_runs.c
        return int(await self._session.scalar(select(func.count()).where(c.attempt_id == attempt_id)) or 0)

    async def list_unfinished(self) -> Sequence[ReviewRun]:
        c = t.review_runs.c
        return await self._all(self._select().where(c.status.in_(ACTIVE_RUN), c.agent_run_id.is_not(None)).limit(200))

    async def has_active(self, attempt_id: uuid.UUID) -> bool:
        c = t.review_runs.c
        stmt = select(exists().where(c.attempt_id == attempt_id, c.status.in_(ACTIVE_RUN)))
        return bool(await self._session.scalar(stmt))


class SqlRequirementResultRepository(SqlRepository[RequirementResult], r.RequirementResultRepository):
    entity = RequirementResult

    async def list_by_run(self, review_run_id: uuid.UUID) -> Sequence[RequirementResult]:
        return await self._all(self._select().where(t.requirement_results.c.review_run_id == review_run_id))


class SqlIndividualQuestionRepository(SqlRepository[IndividualQuestion], r.IndividualQuestionRepository):
    entity = IndividualQuestion

    async def list_by_attempt(self, attempt_id: uuid.UUID) -> Sequence[IndividualQuestion]:
        c = t.individual_questions.c
        return await self._all(self._select().where(c.attempt_id == attempt_id).order_by(c.created_at, c.id))


class SqlFeedbackRepository(SqlRepository[StudentFeedbackItem], r.FeedbackRepository):
    entity = StudentFeedbackItem

    async def list_by_attempt(self, attempt_id: uuid.UUID) -> Sequence[StudentFeedbackItem]:
        c = t.student_feedback_items.c
        return await self._all(self._select().where(c.attempt_id == attempt_id).order_by(c.created_at, c.id))


class SqlGradeRepository(SqlRepository[Grade], r.GradeRepository):
    entity = Grade

    async def get_for_attempt(self, attempt_id: uuid.UUID) -> Grade | None:
        return await self._one(self._select().where(t.grades.c.attempt_id == attempt_id))

    async def get_for_attempt_of(self, assignment_id: uuid.UUID, student_id: uuid.UUID) -> Grade | None:
        s = t.submissions.c
        return await self._one(
            self._select()
            .join(t.submissions, s.current_attempt_id == t.grades.c.attempt_id)
            .where(s.assignment_id == assignment_id, s.student_id == student_id)
        )


class SqlSimilarityRepository(SqlRepository[SimilarityResult], r.SimilarityRepository):
    entity = SimilarityResult

    async def get_for_attempt(self, attempt_id: uuid.UUID) -> SimilarityResult | None:
        return await self._one(self._select().where(t.similarity_results.c.attempt_id == attempt_id))


class SqlAgentChatRepository(SqlRepository[AgentChat], r.AgentChatRepository):
    entity = AgentChat

    async def get_for_version(self, version_id: uuid.UUID) -> AgentChat | None:
        return await self._one(self._select().where(t.agent_chats.c.assignment_version_id == version_id))

    async def get_for_attempt(self, attempt_id: uuid.UUID) -> AgentChat | None:
        return await self._one(self._select().where(t.agent_chats.c.attempt_id == attempt_id))


class SqlAgentRequestRepository(SqlRepository[AgentRequest], r.AgentRequestRepository):
    entity = AgentRequest

    async def get_by_idempotency_key(self, key: str) -> AgentRequest | None:
        return await self._one(self._select().where(t.agent_requests.c.idempotency_key == key))

    async def list_unfinished(self, kind: AgentRequestKind) -> Sequence[AgentRequest]:
        c = t.agent_requests.c
        return await self._all(self._select().where(c.kind == kind, c.status.in_(ACTIVE_RUN)).limit(200))

    async def has_active_for_attempt(self, attempt_id: uuid.UUID) -> bool:
        c = t.agent_requests.c
        stmt = select(exists().where(c.attempt_id == attempt_id, c.status.in_(ACTIVE_RUN)))
        return bool(await self._session.scalar(stmt))

    async def active_for_attempt(self, attempt_id: uuid.UUID, kind: AgentRequestKind) -> AgentRequest | None:
        c = t.agent_requests.c
        stmt = (
            self._select()
            .where(c.attempt_id == attempt_id, c.kind == kind, c.status.in_(ACTIVE_RUN))
            .order_by(c.created_at.desc())
            .limit(1)
        )
        return await self._one(stmt)


class SqlAiDetectionRepository(SqlRepository[AiDetection], r.AiDetectionRepository):
    entity = AiDetection

    async def get_for_attempt(self, attempt_id: uuid.UUID, *, lock: bool = False) -> AiDetection | None:
        stmt = self._select().where(t.ai_detections.c.attempt_id == attempt_id)
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return await self._one(stmt)

    async def list_due(self, now: datetime, stuck_before: datetime, limit: int) -> Sequence[uuid.UUID]:
        c = t.ai_detections.c
        stmt = (
            select(c.attempt_id)
            .where(
                or_(
                    (c.status == AiDetectionStatus.PENDING)
                    & c.next_attempt_at.is_not(None)
                    & (c.next_attempt_at <= now),
                    (c.status == AiDetectionStatus.RUNNING) & (c.started_at <= stuck_before),
                )
            )
            .order_by(c.updated_at)
            .limit(limit)
        )
        return list((await self._session.scalars(stmt)).all())
