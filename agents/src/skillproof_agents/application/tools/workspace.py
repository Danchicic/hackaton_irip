"""Tools that change the sandbox: run commands and scripts, create, edit and delete files.

The sandbox is a disposable copy of the submission, isolated by the backend gateway (workdir only,
timeouts, output limits, audit with the run id). Every tool here is a state-changing action: after
an interrupted run it is never repeated automatically.
"""

from typing import Annotated

from pydantic import AfterValidator, Field

from skillproof_agents.application.tools.base import (
    EvidenceDraft,
    RelPath,
    ToolArgs,
    ToolContext,
    ToolFailure,
    ToolResultData,
    ToolSpec,
    require_sandbox,
    sandbox_abs_path,
)
from skillproof_agents.application.tools.masking import mask_text, truncate, truncate_tail
from skillproof_agents.domain.tools import EvidenceKind, ToolEffect

# Same limit as the backend gateway (`/files/write`).
MAX_WRITE_BYTES = 256 * 1024
MAX_COMMAND_CHARS = 4000
AGENT_DIR = ".skillproof"


def _mutable_path(value: str) -> str:
    """The project root and `.git` stay intact: the gateway refuses them too, this gives a clearer error."""
    if value == ".":
        raise ValueError("path must name a file or directory inside the project, not the project root")
    if ".git" in value.split("/"):
        raise ValueError(".git must not be changed")
    return value


MutablePath = Annotated[RelPath, AfterValidator(_mutable_path)]


class SandboxExecArgs(ToolArgs):
    command: str = Field(
        min_length=1,
        max_length=MAX_COMMAND_CHARS,
        description="Shell command, executed as `sh -c <command>`; pipes, && and redirects are allowed",
    )
    cwd: RelPath = Field(default=".", description="Working directory relative to the project root")
    timeout_s: int | None = Field(default=None, ge=1, le=300, description="Default 60 s, maximum 300 s")


async def sandbox_exec(ctx: ToolContext, args: SandboxExecArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    timeout = min(args.timeout_s or ctx.settings.sandbox_timeout_s, ctx.settings.test_timeout_s)
    result = await sandbox.exec(["sh", "-c", args.command], cwd=sandbox_abs_path(ctx, args.cwd), timeout_s=timeout)
    stdout = mask_text(result.stdout)
    stderr = mask_text(result.stderr)
    # The end of the output (summary, traceback) matters more than the beginning.
    limit = ctx.settings.output_limit
    command = mask_text(args.command)
    excerpt = truncate_tail((stdout + ("\n" + stderr if stderr.strip() else "")).strip(), 800)
    if result.timed_out:
        excerpt += f"\n[превышен таймаут {timeout} с]"
    return ToolResultData(
        result={
            "command": command,
            "cwd": args.cwd,
            "exit_code": result.exit_code,
            "timed_out": result.timed_out,
            "stdout": truncate_tail(stdout, limit),
            "stderr": truncate_tail(stderr, limit // 2),
            "workspace_changed_by_agent": bool(ctx.workspace_changes.paths),
        },
        evidence=[
            EvidenceDraft(EvidenceKind.TEST, f"$ {truncate(command, 200)} → exit {result.exit_code}", excerpt or "")
        ],
    )


class SandboxWriteFileArgs(ToolArgs):
    path: MutablePath = Field(description="File path relative to the project root; parent directories are created")
    content: str = Field(max_length=MAX_WRITE_BYTES, description="Full new text of the file")


async def sandbox_write_file(ctx: ToolContext, args: SandboxWriteFileArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    if len(args.content.encode()) > MAX_WRITE_BYTES:
        raise ToolFailure(f"Файл больше {MAX_WRITE_BYTES // 1024} КБ")
    written = await sandbox.write_file(sandbox_abs_path(ctx, args.path), args.content)
    ctx.workspace_changes.mark(args.path)
    return ToolResultData(
        result={
            "path": args.path,
            "created": written.created,
            "size_bytes": written.size_bytes,
            "lines": args.content.count("\n") + (0 if args.content.endswith("\n") or not args.content else 1),
        }
    )


class SandboxEditFileArgs(ToolArgs):
    path: MutablePath
    old_text: str = Field(min_length=1, max_length=20_000, description="Exact text to replace, as stored in the file")
    new_text: str = Field(max_length=20_000)
    replace_all: bool = Field(default=False, description="Replace every occurrence instead of exactly one")


async def sandbox_edit_file(ctx: ToolContext, args: SandboxEditFileArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    full = sandbox_abs_path(ctx, args.path)
    current = await sandbox.read_file(full, max_bytes=MAX_WRITE_BYTES + 1)
    if current.truncated or len(current.content.encode()) > MAX_WRITE_BYTES:
        raise ToolFailure(f"Файл {args.path} больше {MAX_WRITE_BYTES // 1024} КБ, правка недоступна")
    count = current.content.count(args.old_text)
    if count == 0:
        raise ToolFailure(
            f"Фрагмент не найден в {args.path}. Возьми текст из repo_read_file без номеров строк; "
            "«***» в выводе — маска платформы, а не текст файла"
        )
    if count > 1 and not args.replace_all:
        raise ToolFailure(f"Фрагмент встречается {count} раз: уточни его или передай replace_all=true")
    if args.replace_all:
        updated = current.content.replace(args.old_text, args.new_text)
    else:
        updated = current.content.replace(args.old_text, args.new_text, 1)
    if len(updated.encode()) > MAX_WRITE_BYTES:
        raise ToolFailure(f"После правки файл больше {MAX_WRITE_BYTES // 1024} КБ")
    await sandbox.write_file(full, updated)
    ctx.workspace_changes.mark(args.path)
    return ToolResultData(result={"path": args.path, "replacements": count if args.replace_all else 1})


class SandboxDeleteArgs(ToolArgs):
    path: MutablePath
    recursive: bool = Field(default=False, description="Required to delete a non-empty directory")


async def sandbox_delete(ctx: ToolContext, args: SandboxDeleteArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    deleted = await sandbox.delete_path(sandbox_abs_path(ctx, args.path), recursive=args.recursive)
    ctx.workspace_changes.mark(args.path)
    return ToolResultData(result={"path": args.path, "type": deleted.type, "deleted": True})


def _write(_args: object) -> ToolEffect:
    return ToolEffect.WRITE


WORKSPACE_TOOLS = [
    ToolSpec(
        name="sandbox_exec",
        description=(
            "Выполнить команду оболочки в песочнице с проектом студента (sh -c, по умолчанию в корне проекта): "
            "запустить тесты с нужными флагами, свой скрипт, сборку, утилиту. Возвращает код выхода, stdout и stderr. "
            "Песочница одноразовая, но общая для всех проверок этой сдачи: не останавливай приложение "
            "и не меняй код студента без необходимости."
        ),
        args_model=SandboxExecArgs,
        handler=sandbox_exec,
        effect=_write,
    ),
    ToolSpec(
        name="sandbox_write_file",
        description=(
            "Создать или полностью перезаписать текстовый файл в проекте (до 256 КБ). Свои скрипты и тесты клади "
            f"в каталог {AGENT_DIR}/ в корне проекта, если им не нужно лежать в конкретном месте: pytest "
            "не собирает тесты из скрытых каталогов, и они не смешаются с тестами студента."
        ),
        args_model=SandboxWriteFileArgs,
        handler=sandbox_write_file,
        effect=_write,
    ),
    ToolSpec(
        name="sandbox_edit_file",
        description=(
            "Заменить точный фрагмент текста в файле проекта (old_text → new_text). Фрагмент должен встречаться "
            "ровно один раз, иначе уточни его или передай replace_all=true."
        ),
        args_model=SandboxEditFileArgs,
        handler=sandbox_edit_file,
        effect=_write,
    ),
    ToolSpec(
        name="sandbox_delete",
        description=(
            "Удалить файл или каталог проекта (непустой каталог — только с recursive=true). Убирай за собой свои файлы."
        ),
        args_model=SandboxDeleteArgs,
        handler=sandbox_delete,
        effect=_write,
    ),
]
