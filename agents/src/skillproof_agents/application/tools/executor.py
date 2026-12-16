"""Validates, authorises, executes and journals tool calls proposed by the model."""

import asyncio
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import structlog
from pydantic import ValidationError

from skillproof_agents.application.interfaces.documents import DocumentError
from skillproof_agents.application.interfaces.journal import ToolJournal
from skillproof_agents.application.interfaces.sandbox import (
    SandboxRequestError,
    SandboxUnavailableError,
)
from skillproof_agents.application.runs.emitter import RunEmitter
from skillproof_agents.application.tools.base import ToolContext, ToolFailure, ToolSpec, ToolUnavailable
from skillproof_agents.application.tools.masking import mask_json, truncate
from skillproof_agents.domain.tools import Evidence, ToolCallStatus, ToolEffect

logger = structlog.get_logger(__name__)

TOOL_TIMEOUT_S = 330.0


@dataclass(slots=True)
class ToolBudget:
    max_calls: int
    used: int = 0

    def take(self) -> bool:
        if self.used >= self.max_calls:
            return False
        self.used += 1
        return True

    @property
    def exhausted(self) -> bool:
        return self.used >= self.max_calls


@dataclass(slots=True)
class ToolExecution:
    call_id: str
    name: str
    ok: bool
    result: dict[str, Any] = field(default_factory=dict)
    evidence: list[Evidence] = field(default_factory=list)
    error: str | None = None
    unavailable: bool = False
    limit_reached: bool = False
    draft: dict[str, Any] | None = None

    def to_message_content(self) -> str:
        payload = {
            "tool": self.name,
            "ok": self.ok,
            "unavailable": self.unavailable,
            "error": self.error,
            "result": self.result,
            "evidence": [
                {"id": str(e.id), "kind": e.kind.value, "ref": e.ref, "excerpt": e.excerpt} for e in self.evidence
            ],
        }
        return json.dumps(payload, ensure_ascii=False)


class ToolExecutor:
    def __init__(
        self,
        *,
        ctx: ToolContext,
        journal: ToolJournal,
        tools: Sequence[ToolSpec],
        emitter: RunEmitter,
        budget: ToolBudget,
        node: str,
        blocked_scopes: set[str] | None = None,
    ) -> None:
        self._ctx = ctx
        self._journal = journal
        self._tools = {t.name: t for t in tools}
        self._emitter = emitter
        self._budget = budget
        self._node = node
        self._blocked_scopes = blocked_scopes or set()

    @property
    def tool_names(self) -> list[str]:
        return list(self._tools)

    def openai_tools(self) -> list[dict[str, Any]]:
        return [t.as_openai_tool() for t in self._tools.values()]

    async def execute(self, *, name: str, args: dict[str, Any], call_id: str, scope: str) -> ToolExecution:
        spec = self._tools.get(name)
        if spec is None:
            return ToolExecution(call_id, name, ok=False, error=f"Инструмент {name} недоступен для этой операции")
        try:
            parsed = spec.args_model.model_validate(args)
        except ValidationError as exc:
            return ToolExecution(call_id, name, ok=False, error=f"Неверные аргументы: {exc.errors()[:3]}")
        effect = spec.effect(parsed)
        if effect is ToolEffect.WRITE and scope in self._blocked_scopes:
            # After recovery a state-changing call with unknown outcome is never repeated.
            return ToolExecution(
                call_id,
                name,
                ok=False,
                unavailable=True,
                error="Действие, меняющее состояние, было прервано с неизвестным исходом и не повторяется",
            )
        if not self._budget.take():
            return ToolExecution(
                call_id, name, ok=False, limit_reached=True, error="Исчерпан лимит вызовов инструментов"
            )
        run_id: UUID = self._ctx.run_id
        masked_args = _compact(mask_json(parsed.model_dump(mode="json")))
        journal_id = await self._journal.start_call(
            run_id=run_id, scope=scope, tool=name, effect=effect, args=masked_args
        )
        self._emitter.step(self._node, "started", _describe(name, masked_args), tool=name)
        started = time.monotonic()
        execution = ToolExecution(call_id, name, ok=False)
        status = ToolCallStatus.FAILED
        try:
            async with asyncio.timeout(TOOL_TIMEOUT_S):
                data = await spec.handler(self._ctx, parsed)
            evidence = [
                await self._journal.add_evidence(
                    run_id=run_id,
                    tool_call_id=journal_id,
                    scope=scope,
                    kind=draft.kind,
                    ref=truncate(draft.ref, 300),
                    excerpt=truncate(draft.excerpt, 1200),
                )
                for draft in data.evidence
            ]
            execution = ToolExecution(call_id, name, ok=True, result=data.result, evidence=evidence, draft=data.draft)
            status = ToolCallStatus.FINISHED
        except SandboxUnavailableError as exc:
            error = f"Песочница недоступна: {exc.reason}"
            if exc.status_code == 410 and "app_deploy" in self._tools and name != "app_deploy":
                error += ". Среда выбранной попытки остановлена: запусти её инструментом app_deploy и повтори"
            execution = ToolExecution(call_id, name, ok=False, unavailable=True, error=error)
        except ToolUnavailable as exc:
            execution = ToolExecution(call_id, name, ok=False, unavailable=True, error=str(exc))
        except (SandboxRequestError, ToolFailure, DocumentError) as exc:
            execution = ToolExecution(call_id, name, ok=False, error=str(exc))
        except TimeoutError:
            execution = ToolExecution(call_id, name, ok=False, unavailable=True, error="Превышено время инструмента")
        duration_ms = int((time.monotonic() - started) * 1000)
        await self._journal.finish_call(
            journal_id,
            status=status,
            result={"ok": execution.ok, "evidence_ids": [str(e.id) for e in execution.evidence]},
            error=execution.error,
            duration_ms=duration_ms,
        )
        self._emitter.step(
            self._node,
            "finished" if execution.ok else "failed",
            _describe(name, masked_args) + ("" if execution.ok else f": {execution.error}"),
            tool=name,
        )
        logger.info(
            "tool_call_finished",
            tool=name,
            effect=effect.value,
            status=status.value,
            duration_ms=duration_ms,
            run_id=str(run_id),
        )
        return execution


def _describe(name: str, args: dict[str, Any]) -> str:
    match name:
        case "app_http_request":
            return f"HTTP {args.get('method')} {args.get('path')}"
        case "repo_read_file":
            return f"Чтение файла {args.get('path')}"
        case "repo_search":
            return f"Поиск в коде: {args.get('pattern')}"
        case "repo_list_files":
            return "Структура репозитория"
        case "app_run_tests":
            return "Запуск тестов"
        case "app_logs":
            return "Журнал приложения"
        case "app_restart":
            return "Перезапуск приложения"
        case "app_deploy":
            return "Запуск выбранной работы на сервере"
        case "doc_search":
            return f"Поиск в документе: {args.get('query')}"
        case "doc_read":
            return "Чтение документа"
        case "doc_outline":
            return "Оглавление документа"
        case "memory_search":
            return "Поиск в памяти преподавателя"
        case "report_read":
            return "Чтение отчёта проверки"
        case "draft_scenario":
            return "Черновик сценария проверки"
        case "sandbox_exec":
            return f"Команда: {truncate(str(args.get('command')), 120)}"
        case "sandbox_write_file":
            return f"Запись файла {args.get('path')}"
        case "sandbox_edit_file":
            return f"Правка файла {args.get('path')}"
        case "sandbox_delete":
            return f"Удаление {args.get('path')}"
    return name


JOURNAL_ARG_LIMIT = 2000


def _compact(value: Any) -> Any:
    """Long argument values (file contents written by the agent) are cut before the journal and events."""
    if isinstance(value, str):
        return truncate(value, JOURNAL_ARG_LIMIT)
    if isinstance(value, dict):
        return {k: _compact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_compact(v) for v in value]
    return value
