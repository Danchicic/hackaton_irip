"""Everything a graph run needs, assembled once at startup."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.store.base import BaseStore

from skillproof_agents.application.documents.service import DocumentService
from skillproof_agents.application.graphs.common.llm import TokenUsage
from skillproof_agents.application.interfaces.clock import Clock
from skillproof_agents.application.interfaces.events import RunEventBus
from skillproof_agents.application.interfaces.journal import ToolJournal
from skillproof_agents.application.interfaces.llm import ChatModelFactory
from skillproof_agents.application.interfaces.locks import ProfileLock
from skillproof_agents.application.interfaces.sandbox import SandboxClientFactory
from skillproof_agents.application.interfaces.uow import UnitOfWorkFactory
from skillproof_agents.application.memory.service import MemoryService
from skillproof_agents.application.prompts import Prompt
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.tools.base import ToolSettings
from skillproof_agents.application.tools.executor import ToolBudget


@dataclass(slots=True, frozen=True)
class RunLimits:
    review_timeout_s: float
    chat_timeout_s: float
    max_tool_calls_per_run: int
    max_tool_calls_per_chat_message: int
    max_steps_per_requirement: int
    recursion_limit: int
    max_concurrency: int
    token_budget: int
    max_recoveries: int


@dataclass(slots=True)
class GraphRuntime:
    uow_factory: UnitOfWorkFactory
    models: ChatModelFactory
    checkpointer: BaseCheckpointSaver[Any]
    journal: ToolJournal
    documents: DocumentService
    memory: MemoryService
    sandboxes: SandboxClientFactory
    bus: RunEventBus
    clock: Clock
    limits: RunLimits
    tool_settings: ToolSettings
    store: BaseStore | None = None
    profile_lock: ProfileLock | None = None

    def base_deps(
        self, *, run_id: UUID, emitter: RunEmitter, prompt: Prompt, max_tool_calls: int, max_steps: int
    ) -> dict[str, Any]:
        return {
            "run_id": run_id,
            "model": self.models.create(),
            "structured_method": self.models.structured_method,
            "prompt": prompt,
            "journal": self.journal,
            "emitter": emitter,
            "tool_settings": self.tool_settings,
            "budget": ToolBudget(max_tool_calls),
            "usage": TokenUsage(self.limits.token_budget),
            "max_steps": max_steps,
            "load_document": self.documents.load,
        }

    def graph_config(self, thread_id: str) -> RunnableConfig:
        return {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": self.limits.recursion_limit,
            "max_concurrency": self.limits.max_concurrency,
        }
