"""dishka providers: APP scope for clients and settings, REQUEST scope for the session and services."""

from collections.abc import AsyncIterator

import httpx
from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from taskiq import AsyncBroker

from skillproof.application.academic.demo import DemoBuilder
from skillproof.application.academic.organizer import OrganizerSeeder
from skillproof.application.academic.seed import SeedImporter, UserAdminService
from skillproof.application.agents.processor import AgentRequestProcessor
from skillproof.application.assignments.chat import AssignmentChatService
from skillproof.application.assignments.drafts import AssignmentDraftService
from skillproof.application.detection.service import AiDetectionScheduler, AiDetectionService
from skillproof.application.files.service import FileService
from skillproof.application.identity.auth import AuthService
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.code_hosting import CodeHostingChecker
from skillproof.application.interfaces.detector import DetectorClient
from skillproof.application.interfaces.events import EventPublisher
from skillproof.application.interfaces.health import HealthChecker
from skillproof.application.interfaces.queries import (
    ChannelAccessQueries,
    FileAccessQueries,
    IdentityQueries,
    StudentQueries,
    TeacherAssignmentQueries,
    TeacherSubmissionQueries,
)
from skillproof.application.interfaces.sandbox import SandboxProvider
from skillproof.application.interfaces.security import PasswordHasher, TokenService
from skillproof.application.interfaces.similarity import SimilarityChecker
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.tasks import TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.memory.profile import ProfileService
from skillproof.application.memory.service import MemoryService
from skillproof.application.pipeline.gateway import SandboxGatewayService
from skillproof.application.pipeline.reaper import SandboxReaper
from skillproof.application.pipeline.runner import PipelineService
from skillproof.application.reviews.review import ReviewService
from skillproof.application.reviews.similarity import SimilarityService
from skillproof.application.reviews.source import SubmissionSourceService
from skillproof.application.reviews.submission_chat import SubmissionChatService
from skillproof.application.reviews.teacher_review import TeacherReviewService
from skillproof.application.submissions.service import SubmissionService
from skillproof.config import AgentClientKind, SandboxProviderSetting, Settings, get_settings
from skillproof.infrastructure.agents.fake_client import FakeAgentClient
from skillproof.infrastructure.agents.http_client import HttpAgentClient
from skillproof.infrastructure.clock import SystemClock
from skillproof.infrastructure.db.queries.channels import SqlChannelAccessQueries
from skillproof.infrastructure.db.queries.files import SqlFileAccessQueries
from skillproof.infrastructure.db.queries.identity import SqlIdentityQueries
from skillproof.infrastructure.db.queries.student import SqlStudentQueries
from skillproof.infrastructure.db.queries.submissions import SqlTeacherSubmissionQueries
from skillproof.infrastructure.db.queries.teacher import SqlTeacherAssignmentQueries
from skillproof.infrastructure.db.session import create_engine, create_session_factory
from skillproof.infrastructure.db.uow import SqlUnitOfWork
from skillproof.infrastructure.detector.http_client import HttpDetectorClient
from skillproof.infrastructure.events.redis_publisher import RedisEventPublisher
from skillproof.infrastructure.github import GitHubChecker
from skillproof.infrastructure.health import InfraHealthChecker
from skillproof.infrastructure.sandbox.local_docker import LocalDockerSandboxProvider
from skillproof.infrastructure.sandbox.vm import VmSandboxProvider
from skillproof.infrastructure.security.argon2 import Argon2PasswordHasher
from skillproof.infrastructure.security.jwt import JwtTokenService
from skillproof.infrastructure.similarity.shingles import ShingleSimilarityChecker
from skillproof.infrastructure.storage.minio import MinioFileStorage
from skillproof.infrastructure.tasks.taskiq_queue import TaskiqTaskQueue
from skillproof.presentation.ws.hub import ConnectionHub


class InfrastructureProvider(Provider):
    """Process-wide clients."""

    def __init__(self, settings: Settings, broker: AsyncBroker | None = None) -> None:
        super().__init__()
        self._settings = settings
        self._broker = broker

    @provide(scope=Scope.APP)
    def settings(self) -> Settings:
        return self._settings

    @provide(scope=Scope.APP)
    async def engine(self, settings: Settings) -> AsyncIterator[AsyncEngine]:
        engine = create_engine(settings.database_url)
        yield engine
        await engine.dispose()

    @provide(scope=Scope.APP)
    def session_factory(self, engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
        return create_session_factory(engine)

    @provide(scope=Scope.APP)
    async def redis(self, settings: Settings) -> AsyncIterator[Redis]:
        client = Redis.from_url(settings.redis_url, decode_responses=True)
        yield client
        await client.aclose()

    @provide(scope=Scope.APP)
    async def http(self) -> AsyncIterator[httpx.AsyncClient]:
        async with httpx.AsyncClient(timeout=30) as client:
            yield client

    @provide(scope=Scope.APP)
    def broker(self) -> AsyncBroker:
        if self._broker is not None:
            return self._broker
        from skillproof.infrastructure.tasks.broker import broker

        return broker

    clock = provide(SystemClock, scope=Scope.APP, provides=Clock)
    hasher = provide(Argon2PasswordHasher, scope=Scope.APP, provides=PasswordHasher)
    tokens = provide(JwtTokenService, scope=Scope.APP, provides=TokenService)
    minio = provide(MinioFileStorage, scope=Scope.APP)
    similarity_checker = provide(ShingleSimilarityChecker, scope=Scope.APP, provides=SimilarityChecker)
    hosting = provide(GitHubChecker, scope=Scope.APP, provides=CodeHostingChecker)
    events = provide(RedisEventPublisher, scope=Scope.APP, provides=EventPublisher)
    tasks = provide(TaskiqTaskQueue, scope=Scope.APP, provides=TaskQueue)
    hub = provide(ConnectionHub, scope=Scope.APP)
    health = provide(InfraHealthChecker, scope=Scope.APP, provides=HealthChecker)

    @provide(scope=Scope.APP)
    def storage(self, minio: MinioFileStorage) -> FileStorage:
        return minio

    @provide(scope=Scope.APP)
    def agents(self, settings: Settings, redis: Redis, http: httpx.AsyncClient) -> AgentClient:
        if settings.agent_client is AgentClientKind.HTTP:
            return HttpAgentClient(http, settings)
        return FakeAgentClient(redis, settings, http)

    @provide(scope=Scope.APP)
    def detector(self, settings: Settings, http: httpx.AsyncClient) -> DetectorClient:
        return HttpDetectorClient(http, settings)

    @provide(scope=Scope.APP)
    def sandbox_provider(self, settings: Settings) -> SandboxProvider:
        if settings.sandbox_provider is SandboxProviderSetting.VM:
            return VmSandboxProvider()
        return LocalDockerSandboxProvider(settings.sandbox_image, settings.sandbox_workdir)


class RequestProvider(Provider):
    scope = Scope.REQUEST

    @provide
    async def session(self, factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    uow = provide(SqlUnitOfWork, provides=UnitOfWork)

    identity_queries = provide(SqlIdentityQueries, provides=IdentityQueries)
    teacher_assignment_queries = provide(SqlTeacherAssignmentQueries, provides=TeacherAssignmentQueries)
    teacher_submission_queries = provide(SqlTeacherSubmissionQueries, provides=TeacherSubmissionQueries)
    student_queries = provide(SqlStudentQueries, provides=StudentQueries)
    file_access_queries = provide(SqlFileAccessQueries, provides=FileAccessQueries)
    channel_access_queries = provide(SqlChannelAccessQueries, provides=ChannelAccessQueries)

    services = (
        provide(AuthService)
        + provide(FileService)
        + provide(AssignmentDraftService)
        + provide(AssignmentChatService)
        + provide(MemoryService)
        + provide(ProfileService)
        + provide(SubmissionService)
        + provide(AiDetectionScheduler)
        + provide(AiDetectionService)
        + provide(PipelineService)
        + provide(SandboxGatewayService)
        + provide(SandboxReaper)
        + provide(SimilarityService)
        + provide(ReviewService)
        + provide(SubmissionSourceService)
        + provide(TeacherReviewService)
        + provide(SubmissionChatService)
        + provide(AgentRequestProcessor)
        + provide(SeedImporter)
        + provide(UserAdminService)
        + provide(DemoBuilder)
        + provide(OrganizerSeeder)
    )


def build_container(
    *extra: Provider, settings: Settings | None = None, broker: AsyncBroker | None = None
) -> AsyncContainer:
    return make_async_container(InfrastructureProvider(settings or get_settings(), broker), RequestProvider(), *extra)
