"""Tool specification shared by all agents."""

import posixpath
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated, Any
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict

from skillproof_agents.application.documents.models import ParsedDocument
from skillproof_agents.application.interfaces.sandbox import SandboxClient
from skillproof_agents.domain.tools import EvidenceKind, ToolEffect


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


@dataclass(slots=True)
class EvidenceDraft:
    kind: EvidenceKind
    ref: str
    excerpt: str


@dataclass(slots=True)
class ToolResultData:
    result: dict[str, Any]
    evidence: list[EvidenceDraft] = field(default_factory=list)
    draft: dict[str, Any] | None = None


class ToolFailure(Exception):
    """Expected tool failure that is reported to the model."""


class ToolUnavailable(ToolFailure):
    """The tool could not do its job in this sandbox (e.g. the test runner is missing).

    Says nothing about the student's work: the check becomes `not_checked`, never `failed`.
    """


@dataclass(slots=True)
class ToolSettings:
    output_limit: int = 4000
    sandbox_timeout_s: int = 60
    test_timeout_s: int = 300
    restart_cmd: list[str] = field(default_factory=lambda: ["docker", "compose", "restart"])


@dataclass(slots=True)
class WorkspaceChanges:
    """Paths the agent created, changed or deleted in the sandbox during this run.

    Such files are no longer the student's work: reads of them are flagged and never become
    `file` evidence. Shared by all tool contexts of one run, because review checks run in parallel
    on the same sandbox. Changes made by `sandbox_exec` itself cannot be tracked.
    """

    paths: set[str] = field(default_factory=set)

    def mark(self, rel_path: str) -> None:
        self.paths.add(rel_path)

    def touches(self, rel_path: str) -> bool:
        """True for a changed path or anything inside a changed (e.g. deleted) directory."""
        return any(rel_path == p or rel_path.startswith(p + "/") for p in self.paths)


MemorySearchFn = Callable[[str, int], Awaitable[list[dict[str, Any]]]]
EvidenceIdsFn = Callable[[], Awaitable[set[str]]]


@dataclass(slots=True)
class ToolContext:
    run_id: UUID
    settings: ToolSettings
    sandbox: SandboxClient | None = None
    document: ParsedDocument | None = None
    document_name: str | None = None
    report: dict[str, Any] | None = None
    memory_search: MemorySearchFn | None = None
    known_evidence_ids: EvidenceIdsFn | None = None
    workspace_changes: WorkspaceChanges = field(default_factory=WorkspaceChanges)


Handler = Callable[[ToolContext, Any], Awaitable[ToolResultData]]


@dataclass(slots=True, frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[ToolArgs]
    handler: Handler
    effect: Callable[[Any], ToolEffect] = lambda _args: ToolEffect.READ

    def as_openai_tool(self) -> dict[str, Any]:
        schema = self.args_model.model_json_schema()
        schema.pop("title", None)
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": schema},
        }


def safe_relative_path(value: str) -> str:
    """Normalise a repository path and reject anything outside the working directory."""
    value = value.strip().replace("\\", "/")
    if "\x00" in value:
        raise ValueError("path contains NUL")
    if value.startswith("/"):
        raise ValueError("absolute paths are not allowed")
    normalized = posixpath.normpath(value or ".")
    if normalized == ".." or normalized.startswith("../"):
        raise ValueError("path escapes the working directory")
    return normalized


RelPath = Annotated[str, AfterValidator(safe_relative_path)]


def sandbox_abs_path(ctx: ToolContext, rel: str) -> str:
    """Absolute sandbox path for a path relative to the project directory."""
    sandbox = require_sandbox(ctx)
    return sandbox.workdir if rel == "." else posixpath.join(sandbox.workdir, rel)


def sandbox_rel_path(ctx: ToolContext, path: str) -> str:
    """Path relative to the project directory, as the model sees it."""
    workdir = require_sandbox(ctx).workdir.rstrip("/")
    if path.startswith(workdir + "/"):
        return path[len(workdir) + 1 :]
    return path.removeprefix("./")


def require_sandbox(ctx: ToolContext) -> SandboxClient:
    if ctx.sandbox is None:
        raise ToolFailure("Песочница не передана для этой сдачи")
    return ctx.sandbox


def require_document(ctx: ToolContext) -> ParsedDocument:
    if ctx.document is None:
        raise ToolFailure("Документ не загружен")
    return ctx.document
