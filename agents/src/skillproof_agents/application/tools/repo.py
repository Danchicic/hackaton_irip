"""Read-only repository tools on the sandbox."""

from pydantic import Field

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
    sandbox_rel_path,
)
from skillproof_agents.application.tools.masking import mask_text, truncate
from skillproof_agents.domain.tools import EvidenceKind

_EXCLUDED_DIRS = (".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target")
MAX_READ_LINES = 300
AGENT_CHANGED_NOTE = "Файл создан или изменён агентом в этом запуске: это не код студента и не подтверждение"


def search_command(pattern: str, path: str) -> list[str]:
    """Portable recursive search: the sandbox is Alpine (BusyBox grep has no -r --exclude-dir, no -I).

    Excluded directories are pruned by ``find``; ``grep -H`` keeps the file name for single-file batches.
    Exit codes stay grep-like: 0 — matches, 1 — none, >1 — error.
    """
    prune: list[str] = ["("]
    for index, name in enumerate(_EXCLUDED_DIRS):
        prune += (["-o"] if index else []) + ["-name", name]
    prune += [")", "-prune"]
    return [
        "find",
        path,
        *prune,
        "-o",
        "-type",
        "f",
        "-exec",
        "grep",
        "-nHE",
        "-m",
        "20",
        "-e",
        pattern,
        "--",
        "{}",
        "+",
    ]


class RepoListFilesArgs(ToolArgs):
    path: RelPath = "."
    depth: int = Field(default=2, ge=1, le=5)


async def repo_list_files(ctx: ToolContext, args: RepoListFilesArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    entries = await sandbox.list_files(sandbox_abs_path(ctx, args.path), depth=args.depth)
    visible = [
        e for e in entries if not any(part in _EXCLUDED_DIRS for part in sandbox_rel_path(ctx, e.path).split("/"))
    ]
    limited = visible[:400]
    return ToolResultData(
        result={
            "path": args.path,
            "entries": [_entry(ctx, e.path, e.type, e.size) for e in limited],
            "truncated": len(visible) > len(limited),
        }
    )


def _entry(ctx: ToolContext, path: str, kind: str, size: int | None) -> dict[str, object]:
    rel = sandbox_rel_path(ctx, path)
    entry: dict[str, object] = {"path": rel, "type": kind, "size": size}
    if ctx.workspace_changes.touches(rel):
        entry["changed_by_agent"] = True
    return entry


class RepoReadFileArgs(ToolArgs):
    path: RelPath
    start_line: int = Field(default=1, ge=1)
    end_line: int | None = Field(default=None, ge=1)


async def repo_read_file(ctx: ToolContext, args: RepoReadFileArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    content = await sandbox.read_file(sandbox_abs_path(ctx, args.path), max_bytes=256_000)
    lines = content.content.splitlines()
    if not lines:
        raise ToolFailure(f"Файл {args.path} пуст или не является текстом")
    start = min(args.start_line, len(lines))
    end = min(args.end_line or start + MAX_READ_LINES - 1, start + MAX_READ_LINES - 1, len(lines))
    window = lines[start - 1 : end]
    numbered = "\n".join(f"{start + i:>5}| {mask_text(line, code=True)}" for i, line in enumerate(window))
    ref = f"{args.path}:{start}-{end}"
    result: dict[str, object] = {
        "path": args.path,
        "start_line": start,
        "end_line": end,
        "total_lines": len(lines),
        "content": truncate(numbered, ctx.settings.output_limit),
    }
    if ctx.workspace_changes.touches(args.path):
        result["changed_by_agent"] = True
        result["note"] = AGENT_CHANGED_NOTE
        return ToolResultData(result=result)
    return ToolResultData(result=result, evidence=[EvidenceDraft(EvidenceKind.FILE, ref, truncate(numbered, 600))])


class RepoSearchArgs(ToolArgs):
    pattern: str = Field(min_length=1, max_length=200, description="Extended regular expression")
    path: RelPath = "."
    max_results: int = Field(default=20, ge=1, le=50)


async def repo_search(ctx: ToolContext, args: RepoSearchArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    # The command is built by the service from a fixed template; the model only fills
    # the pattern, which is passed as a separate argv element after `--`.
    cmd = search_command(args.pattern, args.path)
    result = await sandbox.exec(cmd, cwd=sandbox.workdir, timeout_s=ctx.settings.sandbox_timeout_s)
    if result.exit_code not in (0, 1):
        raise ToolFailure(f"Поиск завершился с ошибкой: {truncate(mask_text(result.stderr), 300)}")
    matches: list[dict[str, object]] = []
    for line in result.stdout.splitlines():
        parts = line.split(":", 2)
        if len(parts) != 3 or not parts[1].isdigit():
            continue
        match: dict[str, object] = {
            "path": sandbox_rel_path(ctx, parts[0]),
            "line": int(parts[1]),
            "text": truncate(mask_text(parts[2].strip(), code=True), 240),
        }
        if ctx.workspace_changes.touches(str(match["path"])):
            match["changed_by_agent"] = True
        matches.append(match)
        if len(matches) >= args.max_results:
            break
    student_matches = [m for m in matches if not m.get("changed_by_agent")]
    evidence = [
        EvidenceDraft(EvidenceKind.FILE, f"{m['path']}:{m['line']}", str(m["text"])) for m in student_matches[:3]
    ]
    return ToolResultData(
        result={"pattern": args.pattern, "matches": matches, "total": len(matches)},
        evidence=evidence,
    )


REPO_TOOLS = [
    ToolSpec(
        name="repo_list_files",
        description="Список файлов репозитория студента (относительные пути).",
        args_model=RepoListFilesArgs,
        handler=repo_list_files,
    ),
    ToolSpec(
        name="repo_read_file",
        description="Прочитать файл репозитория с номерами строк (до 300 строк за вызов).",
        args_model=RepoReadFileArgs,
        handler=repo_read_file,
    ),
    ToolSpec(
        name="repo_search",
        description="Поиск по коду репозитория (расширенное регулярное выражение grep -E).",
        args_model=RepoSearchArgs,
        handler=repo_search,
    ),
]
