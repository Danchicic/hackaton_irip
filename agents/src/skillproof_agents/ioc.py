"""Composition root: the only module that knows every layer."""

from collections.abc import AsyncIterator
from typing import Any

from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore
from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from skillproof_agents.application.chats.runner import ChatRunner
from skillproof_agents.application.chats.service import ChatService
from skillproof_agents.application.documents.service import DocumentService
from skillproof_agents.application.interfaces.clock import Clock, SystemClock
from skillproof_agents.application.interfaces.events import RunEventBus
from skillproof_agents.application.interfaces.journal import ToolJournal
from skillproof_agents.application.interfaces.llm import ChatModelFactory, EmbeddingModel
from skillproof_agents.application.interfaces.locks import ProfileLock
from skillproof_agents.application.interfaces.memory_index import MemoryIndex
from skillproof_agents.application.interfaces.queue import RunQueue
from skillproof_agents.application.interfaces.sandbox import SandboxClientFactory
from skillproof_agents.application.interfaces.uow import UnitOfWorkFactory
from skillproof_agents.application.memory.service import MemoryService
from skillproof_agents.application.profile.service import ProfileService
from skillproof_agents.application.reviews.processor import ReviewProcessor
from skillproof_agents.application.reviews.service import ReviewService
from skillproof_agents.application.runs.journal import UowToolJournal
from skillproof_agents.application.runs.runtime import GraphRuntime, RunLimits
from skillproof_agents.application.runs.service import RunService
from skillproof_agents.application.tools.base import ToolSettings
from skillproof_agents.config import Settings
from skillproof_agents.infrastructure.checkpointer import postgres_checkpointer, postgres_store
from skillproof_agents.infrastructure.db.locks import PostgresProfileLock
from skillproof_agents.infrastructure.db.queue import PostgresRunQueue
from skillproof_agents.infrastructure.db.session import create_engine, create_session_factory
from skillproof_agents.infrastructure.db.uow import SqlUnitOfWorkFactory
from skillproof_agents.infrastructure.documents.parser import DefaultDocumentParser
from skillproof_agents.infrastructure.documents.source import HttpDocumentSource
from skillproof_agents.infrastructure.events import InMemoryRunEventBus
from skillproof_agents.infrastructure.llm.factory import (
    FakeChatModelFactory,
    HashEmbeddingModel,
    OpenAIChatModelFactory,
    OpenAIEmbeddingModel,
)
from skillproof_agents.infrastructure.qdrant import QdrantMemoryIndex, collection_name
from skillproof_agents.infrastructure.sandbox.fake import FakeSandboxClientFactory
from skillproof_agents.infrastructure.sandbox.gateway import GatewaySandboxClientFactory


class InfrastructureProvider(Provider):
    scope = Scope.APP

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self._settings = settings

    @provide
    def settings(self) -> Settings:
        return self._settings

    @provide
    def clock(self) -> Clock:
        return SystemClock()

    @provide
    async def engine(self, settings: Settings) -> AsyncIterator[AsyncEngine]:
        engine = create_engine(settings.database_url)
        yield engine
        await engine.dispose()

    @provide
    def session_factory(self, engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
        return create_session_factory(engine)

    @provide
    def uow_factory(self, factory: async_sessionmaker[AsyncSession]) -> UnitOfWorkFactory:
        return SqlUnitOfWorkFactory(factory)

    @provide
    def queue(self, factory: async_sessionmaker[AsyncSession]) -> RunQueue:
        return PostgresRunQueue(factory)

    @provide
    async def checkpointer(self, settings: Settings) -> AsyncIterator[BaseCheckpointSaver[Any]]:
        async with postgres_checkpointer(settings.database_url) as saver:
            yield saver

    @provide
    async def profile_store(self, settings: Settings) -> AsyncIterator[BaseStore]:
        async with postgres_store(settings.database_url) as store:
            yield store

    @provide
    def profile_lock(self, engine: AsyncEngine) -> ProfileLock:
        return PostgresProfileLock(engine)

    @provide
    def chat_models(self, settings: Settings) -> ChatModelFactory:
        if settings.llm_provider == "openai":
            return OpenAIChatModelFactory(settings)
        return FakeChatModelFactory()

    @provide
    def embeddings(self, settings: Settings) -> EmbeddingModel:
        if settings.llm_provider == "openai":
            return OpenAIEmbeddingModel(settings)
        return HashEmbeddingModel(settings.embedding_dimensions)

    @provide
    async def qdrant(self, settings: Settings) -> AsyncIterator[AsyncQdrantClient]:
        client = AsyncQdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key.get_secret_value() if settings.qdrant_api_key else None,
            timeout=settings.qdrant_timeout_s,
        )
        yield client
        await client.close()

    @provide
    def memory_index(self, client: AsyncQdrantClient, embeddings: EmbeddingModel, settings: Settings) -> MemoryIndex:
        name = collection_name(settings.qdrant_collection_prefix, embeddings.model_name, embeddings.dimension)
        return QdrantMemoryIndex(client, name, embeddings.dimension)

    @provide
    def sandboxes(self, settings: Settings) -> SandboxClientFactory:
        if settings.sandbox_client == "fake":
            return FakeSandboxClientFactory()
        return GatewaySandboxClientFactory(settings.sandbox_timeout_s, settings.backend_url)

    @provide
    def bus(self) -> RunEventBus:
        return InMemoryRunEventBus()


class ApplicationProvider(Provider):
    scope = Scope.APP

    @provide
    def journal(self, uow: UnitOfWorkFactory, clock: Clock) -> ToolJournal:
        return UowToolJournal(uow, clock)

    @provide
    def documents(self, uow: UnitOfWorkFactory, settings: Settings) -> DocumentService:
        return DocumentService(
            uow,
            HttpDocumentSource(max_bytes=settings.document_max_bytes, timeout_s=settings.document_download_timeout_s),
            DefaultDocumentParser(),
            text_limit=settings.document_text_limit,
        )

    @provide
    def memory(
        self, uow: UnitOfWorkFactory, index: MemoryIndex, embeddings: EmbeddingModel, clock: Clock
    ) -> MemoryService:
        return MemoryService(uow, index, embeddings, clock)

    @provide
    def runtime(
        self,
        settings: Settings,
        uow: UnitOfWorkFactory,
        models: ChatModelFactory,
        checkpointer: BaseCheckpointSaver[Any],
        store: BaseStore,
        journal: ToolJournal,
        documents: DocumentService,
        memory: MemoryService,
        sandboxes: SandboxClientFactory,
        bus: RunEventBus,
        clock: Clock,
        profile_lock: ProfileLock,
    ) -> GraphRuntime:
        return GraphRuntime(
            uow_factory=uow,
            models=models,
            checkpointer=checkpointer,
            store=store,
            profile_lock=profile_lock,
            journal=journal,
            documents=documents,
            memory=memory,
            sandboxes=sandboxes,
            bus=bus,
            clock=clock,
            limits=limits_from(settings),
            tool_settings=ToolSettings(
                output_limit=settings.tool_output_limit,
                sandbox_timeout_s=int(settings.sandbox_timeout_s),
                restart_cmd=list(settings.sandbox_restart_cmd),
            ),
        )

    @provide
    def runs(self, uow: UnitOfWorkFactory, clock: Clock) -> RunService:
        return RunService(uow, clock)

    @provide
    def chat_runner(self, runtime: GraphRuntime) -> ChatRunner:
        return ChatRunner(runtime)

    @provide
    def chats(
        self, uow: UnitOfWorkFactory, runs: RunService, runner: ChatRunner, bus: RunEventBus, clock: Clock
    ) -> ChatService:
        return ChatService(uow, runs, runner, bus, clock)

    @provide
    def reviews(self, runs: RunService) -> ReviewService:
        return ReviewService(runs)

    @provide
    def profile(
        self,
        settings: Settings,
        uow: UnitOfWorkFactory,
        runs: RunService,
        store: BaseStore,
        lock: ProfileLock,
        models: ChatModelFactory,
        clock: Clock,
    ) -> ProfileService:
        return ProfileService(
            uow=uow,
            runs=runs,
            store=store,
            lock=lock,
            models=models,
            clock=clock,
            token_budget=settings.token_budget_per_run,
        )

    @provide
    def review_processor(self, runtime: GraphRuntime, profile: ProfileService) -> ReviewProcessor:
        return ReviewProcessor(runtime, profile)


def limits_from(settings: Settings) -> RunLimits:
    return RunLimits(
        review_timeout_s=settings.review_run_timeout_s,
        chat_timeout_s=settings.chat_run_timeout_s,
        max_tool_calls_per_run=settings.max_tool_calls_per_run,
        max_tool_calls_per_chat_message=settings.max_tool_calls_per_chat_message,
        max_steps_per_requirement=settings.max_steps_per_requirement,
        recursion_limit=settings.graph_recursion_limit,
        max_concurrency=settings.graph_max_concurrency,
        token_budget=settings.token_budget_per_run,
        max_recoveries=settings.max_recoveries,
    )


def make_container(settings: Settings, *extra: Provider) -> AsyncContainer:
    return make_async_container(InfrastructureProvider(settings), ApplicationProvider(), *extra)
