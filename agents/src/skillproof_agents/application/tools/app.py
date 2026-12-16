"""Tools that run the student's application inside the sandbox."""

import json
import posixpath
import re
from typing import Any, Literal

from pydantic import Field, field_validator

from skillproof_agents.application.interfaces.sandbox import SandboxClient
from skillproof_agents.application.tools.base import (
    EvidenceDraft,
    ToolArgs,
    ToolContext,
    ToolFailure,
    ToolResultData,
    ToolSpec,
    ToolUnavailable,
    require_sandbox,
    safe_relative_path,
)
from skillproof_agents.application.tools.masking import fingerprint_emails, mask_body, mask_text, truncate
from skillproof_agents.domain.tools import EvidenceKind, ToolEffect

HttpMethod = Literal["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"]
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_FORBIDDEN_HEADERS = frozenset({"host", "content-length", "transfer-encoding", "connection"})


class AppHttpRequestArgs(ToolArgs):
    method: HttpMethod = "GET"
    path: str = Field(min_length=1, max_length=500, description="Path on the student app, e.g. /users")
    headers: dict[str, str] = Field(default_factory=dict)
    json_body: Any | None = None
    body: str | None = Field(default=None, max_length=20_000)
    timeout_s: int = Field(default=15, ge=1, le=60)

    @field_validator("path")
    @classmethod
    def _relative_url(cls, value: str) -> str:
        if not value.startswith("/") or "://" in value or value.startswith("//"):
            raise ValueError("path must be a relative URL starting with '/'")
        return value

    @field_validator("headers")
    @classmethod
    def _limit_headers(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > 10:
            raise ValueError("too many headers")
        return {k: v for k, v in value.items() if k.lower() not in _FORBIDDEN_HEADERS}


def http_effect(args: AppHttpRequestArgs) -> ToolEffect:
    return ToolEffect.READ if args.method in READ_METHODS else ToolEffect.WRITE


async def app_http_request(ctx: ToolContext, args: AppHttpRequestArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    response = await sandbox.http_request(
        method=args.method,
        path=args.path,
        headers=args.headers,
        json_body=args.json_body,
        body=args.body,
        timeout_s=args.timeout_s,
    )
    if response.status == 0:
        # curl got no HTTP response at all: the app is not reachable. That is a fact about the environment,
        # not about the student's work, so the check must become `not_checked` instead of a failure.
        raise ToolUnavailable(
            f"Приложение не ответило на {args.method} {args.path}: нет HTTP-ответа (сервис не запущен или "
            "слушает другой порт). Это сбой запуска, а не нарушение требования"
        )
    body, masked_keys = mask_body(fingerprint_emails(response.body))
    headers = {
        k.lower(): mask_text(v)
        for k, v in response.headers.items()
        if k.lower() in {"content-type", "location", "www-authenticate"}
    }
    excerpt = truncate(body, 500)
    if masked_keys:
        # Masking is done by SkillProof, not by the app: without saying so explicitly the model reads
        # "hidden" as "the app does not expose it" and misses leaks (eval test_review_finds_hash_leak).
        excerpt += f"\n{SECRET_FIELDS_NOTE}: {', '.join(masked_keys)}]"
    sent = request_excerpt(args)
    if sent:
        # The request body is part of the fact: two answers prove "same e-mail → 201, then 409" only together
        # with what was sent. E-mails become fingerprints, passwords and other secrets are masked.
        excerpt = f"запрос: {sent}\nответ: {excerpt}"
    return ToolResultData(
        result={
            "method": args.method,
            "path": args.path,
            "status": response.status,
            "headers": headers,
            "body_excerpt": truncate(body, ctx.settings.output_limit),
            "masked_keys": masked_keys,
            "masking_note": f"{SECRET_FIELDS_NOTE}: {', '.join(masked_keys)}]" if masked_keys else None,
            "elapsed_ms": response.elapsed_ms,
        },
        evidence=[EvidenceDraft(EvidenceKind.HTTP, f"{args.method} {args.path} → {response.status}", excerpt)],
    )


def request_excerpt(args: AppHttpRequestArgs) -> str:
    if args.json_body is not None:
        raw = json.dumps(args.json_body, ensure_ascii=False)
    elif args.body:
        raw = args.body
    else:
        return ""
    masked, _ = mask_body(fingerprint_emails(raw))
    return truncate(masked, 300)


SECRET_FIELDS_NOTE = (
    "[ВНИМАНИЕ: приложение фактически вернуло клиенту значения этих полей; "
    "«***» поставила платформа SkillProof, чтобы не показывать секрет модели. "
    "Поля с секретами присутствуют в ответе"
)


class AppLogsArgs(ToolArgs):
    tail: int = Field(default=100, ge=1, le=1000)


async def app_logs(ctx: ToolContext, args: AppLogsArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    raw = await sandbox.logs(tail=args.tail)
    lines = [mask_text(line) for line in raw.splitlines()][-args.tail :]
    text = "\n".join(lines)
    return ToolResultData(
        result={"lines": truncate(text, ctx.settings.output_limit), "count": len(lines)},
        evidence=[
            EvidenceDraft(
                EvidenceKind.LOG,
                f"журнал приложения, последние {len(lines)} строк",
                truncate("\n".join(lines[-15:]), 800),
            )
        ],
    )


class AppRunTestsArgs(ToolArgs):
    path: str | None = Field(default=None, description="Optional relative path with tests")
    service: str | None = Field(
        default=None,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$",
        description="Compose service to run tests in; by default the running service built from the repository root",
    )

    @field_validator("path")
    @classmethod
    def _safe(cls, value: str | None) -> str | None:
        return safe_relative_path(value) if value else None


STACK_MARKERS: list[tuple[str, str]] = [
    ("pyproject.toml", "python"),
    ("requirements.txt", "python"),
    ("setup.py", "python"),
    ("package.json", "node"),
    ("go.mod", "go"),
    ("pom.xml", "maven"),
    ("build.gradle", "gradle"),
    ("build.gradle.kts", "gradle"),
]


def test_command(stack: str, path: str | None, *, coverage: bool = True) -> list[str]:
    """Test commands come from fixed templates per stack, never from the model."""
    match stack:
        case "python":
            cmd = ["python", "-m", "pytest", "-q"]
            if coverage:
                cmd += ["--cov", "--cov-report=term"]
            return cmd + ([path] if path else [])
        case "node":
            return ["npm", "test", "--silent"]
        case "go":
            return ["go", "test", "-cover", f"./{path}/..." if path else "./..."]
        case "maven":
            return ["mvn", "-q", "test"]
        case "gradle":
            return ["gradle", "test"]
    raise ToolFailure(f"Неизвестный стек проекта: {stack}")


async def detect_stack(sandbox: SandboxClient) -> str | None:
    entries = await sandbox.list_files(sandbox.workdir, depth=1)
    names = {e.path.rstrip("/").rsplit("/", 1)[-1] for e in entries}
    return next((stack for marker, stack in STACK_MARKERS if marker in names), None)


_PY_COVERAGE = re.compile(r"^TOTAL\s+.*?(\d+(?:\.\d+)?)%\s*$", re.MULTILINE)
_GO_COVERAGE = re.compile(r"coverage:\s*(\d+(?:\.\d+)?)% of statements")
_SUMMARY = re.compile(r"(\d+\s+(passed|failed|error|errors|skipped)|Tests?:|FAIL|ok\s)", re.IGNORECASE)


def parse_coverage(output: str) -> float | None:
    found = _PY_COVERAGE.findall(output) or _GO_COVERAGE.findall(output)
    return float(found[-1]) if found else None


async def running_services(ctx: ToolContext, sandbox: SandboxClient) -> list[str]:
    result = await sandbox.exec(
        ["docker", "compose", "ps", "--services", "--status", "running"],
        cwd=sandbox.workdir,
        timeout_s=ctx.settings.sandbox_timeout_s,
    )
    if result.exit_code != 0:
        raise ToolUnavailable(
            f"Не удалось получить список сервисов docker compose: {truncate(mask_text(result.stderr), 300)}"
        )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


async def build_contexts(ctx: ToolContext, sandbox: SandboxClient) -> dict[str, str]:
    """Service name -> normalized absolute build context; services without `build` are left out."""
    result = await sandbox.exec(
        ["docker", "compose", "config", "--format", "json"],
        cwd=sandbox.workdir,
        timeout_s=ctx.settings.sandbox_timeout_s,
    )
    if result.exit_code != 0:
        return {}
    try:
        services = json.loads(result.stdout).get("services") or {}
    except json.JSONDecodeError, AttributeError:
        return {}
    contexts: dict[str, str] = {}
    for name, service in services.items():
        build = service.get("build") if isinstance(service, dict) else None
        context = build.get("context") if isinstance(build, dict) else build
        if isinstance(context, str):
            contexts[name] = posixpath.normpath(posixpath.join(sandbox.workdir, context))
    return contexts


def choose_test_service(running: list[str], contexts: dict[str, str], workdir: str, requested: str | None) -> str:
    """Tests run where the student's dependencies are installed: inside the service built from the repo."""
    if requested is not None:
        if requested not in running:
            raise ToolFailure(f"Сервис {requested} не запущен; запущены: {', '.join(running) or 'нет'}")
        return requested
    root = posixpath.normpath(workdir)
    from_root = sorted(name for name in running if contexts.get(name) == root)
    built = sorted(name for name in running if name in contexts)
    candidates = from_root or built or (running if len(running) == 1 else [])
    if not candidates:
        raise ToolUnavailable(
            "Не найден запущенный сервис docker compose, собранный из репозитория"
            + (f" (запущены: {', '.join(running)})" if running else "")
        )
    return candidates[0]


# The runner itself could not start: the student's tests did not run, so this is no verdict on them.
_LAUNCH_FAILURE = re.compile(
    r"OCI runtime exec failed|executable file not found|No module named pytest|service \"?[\w.-]+\"? is not running",
    re.IGNORECASE,
)


def launch_failure(output: str, exit_code: int) -> str | None:
    if exit_code == 0:
        return None
    line = next((line.strip() for line in output.splitlines() if _LAUNCH_FAILURE.search(line)), None)
    if line:
        return line
    if exit_code in (126, 127):
        return f"exit code {exit_code}"
    return None


async def app_run_tests(ctx: ToolContext, args: AppRunTestsArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    stack = await detect_stack(sandbox)
    if stack is None:
        raise ToolFailure("Не удалось определить стек проекта для запуска тестов")
    running = await running_services(ctx, sandbox)
    contexts = await build_contexts(ctx, sandbox) if args.service is None else {}
    service = choose_test_service(running, contexts, sandbox.workdir, args.service)
    exec_prefix = ["docker", "compose", "exec", "-T", service]
    cmd = exec_prefix + test_command(stack, args.path)
    timeout = ctx.settings.test_timeout_s
    result = await sandbox.exec(cmd, cwd=sandbox.workdir, timeout_s=timeout)
    output = result.stdout + "\n" + result.stderr
    if stack == "python" and "unrecognized arguments: --cov" in output:
        cmd = exec_prefix + test_command(stack, args.path, coverage=False)
        result = await sandbox.exec(cmd, cwd=sandbox.workdir, timeout_s=timeout)
        output = result.stdout + "\n" + result.stderr
    output = mask_text(output)
    failure = launch_failure(output, result.exit_code)
    if failure is not None and not result.timed_out:
        raise ToolUnavailable(f"Тесты не запустились в сервисе {service}: {truncate(failure, 200)}")
    summary_lines = [line for line in output.splitlines() if _SUMMARY.search(line)]
    summary = summary_lines[-1].strip() if summary_lines else f"exit code {result.exit_code}"
    coverage = parse_coverage(output)
    passed = result.exit_code == 0 and not result.timed_out
    excerpt = summary + (f"; покрытие {coverage:g}%" if coverage is not None else "")
    if result.timed_out:
        excerpt += "; превышен таймаут"
    workspace_changed = bool(ctx.workspace_changes.paths)
    if workspace_changed:
        # Tests ran on a working copy the agent has changed: the result is not the student's code alone.
        excerpt += "; рабочая копия изменена агентом"
    return ToolResultData(
        result={
            "workspace_changed_by_agent": workspace_changed,
            "changed_paths": sorted(ctx.workspace_changes.paths)[:50],
            "stack": stack,
            "service": service,
            "command": " ".join(cmd),
            "exit_code": result.exit_code,
            "timed_out": result.timed_out,
            "passed": passed,
            "summary": summary,
            "coverage": coverage,
            "output_tail": truncate("\n".join(output.splitlines()[-40:]), ctx.settings.output_limit),
        },
        evidence=[EvidenceDraft(EvidenceKind.TEST, f"{' '.join(cmd)} → exit {result.exit_code}", excerpt)],
    )


class AppRestartArgs(ToolArgs):
    pass


class AppDeployArgs(ToolArgs):
    pass


async def app_deploy(ctx: ToolContext, _args: AppDeployArgs) -> ToolResultData:
    """Launch the selected attempt's version from its stored snapshot in the attempt's own sandbox.

    The gateway takes the attempt and the version from the chat token, never from the model: the agent cannot
    launch another student's work or another version.
    """
    sandbox = require_sandbox(ctx)
    result = await sandbox.deploy()
    deployed = result.status == "deployed"
    if deployed:
        # A fresh copy of the student's version: earlier edits by the agent are gone.
        ctx.workspace_changes.paths.clear()
    outcome = f"сервисы запущены: {', '.join(result.services) or 'нет'}" if deployed else "запуск не удался"
    log_tail = mask_text(result.log_tail)
    return ToolResultData(
        result={
            "status": result.status,
            "attempt_number": result.attempt_number,
            "version": result.version,
            "services": result.services,
            "duration_ms": result.duration_ms,
            "reason": result.reason,
            "log_tail": truncate("\n".join(log_tail.splitlines()[-30:]), ctx.settings.output_limit),
        },
        evidence=[
            EvidenceDraft(
                EvidenceKind.LOG,
                f"запуск попытки {result.attempt_number} ({result.version[:30]}…) → {outcome}",
                truncate("\n".join(log_tail.splitlines()[-12:]), 800),
            )
        ],
    )


async def app_restart(ctx: ToolContext, _args: AppRestartArgs) -> ToolResultData:
    sandbox = require_sandbox(ctx)
    result = await sandbox.exec(
        list(ctx.settings.restart_cmd), cwd=sandbox.workdir, timeout_s=ctx.settings.sandbox_timeout_s
    )
    return ToolResultData(
        result={
            "exit_code": result.exit_code,
            "output": truncate(mask_text(result.stdout + result.stderr), 1000),
        }
    )


APP_TOOLS = [
    ToolSpec(
        name="app_http_request",
        description=(
            "HTTP-запрос к запущенному приложению студента изнутри песочницы. "
            "GET только читает; POST/PUT/PATCH/DELETE меняют состояние приложения."
        ),
        args_model=AppHttpRequestArgs,
        handler=app_http_request,
        effect=http_effect,
    ),
    ToolSpec(
        name="app_logs",
        description="Последние строки журнала приложения студента.",
        args_model=AppLogsArgs,
        handler=app_logs,
    ),
    ToolSpec(
        name="app_run_tests",
        description=(
            "Запустить тесты проекта с покрытием внутри запущенного сервиса docker compose "
            "(команда выбирается по стеку проекта, сервис — собранный из корня репозитория)."
        ),
        args_model=AppRunTestsArgs,
        handler=app_run_tests,
        effect=lambda _args: ToolEffect.WRITE,
    ),
    ToolSpec(
        name="app_restart",
        description="Перезапустить приложение студента.",
        args_model=AppRestartArgs,
        handler=app_restart,
        effect=lambda _args: ToolEffect.WRITE,
    ),
]


DEPLOY_TOOL = ToolSpec(
    name="app_deploy",
    description=(
        "Запустить выбранную работу на сервере: развернуть сданную версию этой попытки с нуля в её песочнице "
        "(распаковка снимка, сборка, docker compose up). Нужен, когда среда остановлена или преподаватель "
        "просит запустить работу. Другие инструменты ВМ работают только в запущенной среде."
    ),
    args_model=AppDeployArgs,
    handler=app_deploy,
    effect=lambda _args: ToolEffect.WRITE,
)
