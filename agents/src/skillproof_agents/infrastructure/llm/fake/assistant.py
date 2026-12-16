"""Fake AssistantAgent behaviour for the submission chat."""

import re
from typing import Any

from skillproof_agents.application.documents.search import stems
from skillproof_agents.infrastructure.llm.fake.common import Observation, find_route, route_hint

SCENARIO_RE = re.compile(r"сохрани|оформи|сценари|черновик", re.IGNORECASE)
RUN_RE = re.compile(r"запуст|прогон|выполни\s+тест|run\b", re.IGNORECASE)
TESTS_RE = re.compile(r"тест", re.IGNORECASE)
DOUBLE_RE = re.compile(r"дважды|два\s+раза|повтор|одним\s+и\s+тем\s+же|тем\s+же|одним", re.IGNORECASE)
LOGS_RE = re.compile(r"лог|журнал", re.IGNORECASE)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
LAUNCH_RE = re.compile(r"запусти\w*\s+(выбранн\w+\s+)?(работ|приложени|проект)|на\s+сервере|разверн", re.IGNORECASE)


def _message(ctx: dict[str, Any]) -> str:
    return str(ctx.get("teacher_message") or "")


def _double_registration(ctx: dict[str, Any]) -> bool:
    message = _message(ctx).lower()
    return "регистр" in message and bool(DOUBLE_RE.search(message))


def next_action(
    ctx: dict[str, Any], turn: list[Observation], history: list[Observation], tools: list[str]
) -> tuple[str, dict[str, Any]] | None:
    message = _message(ctx)
    if any(o.unavailable for o in turn):
        return None
    if ctx.get("submission_format") == "file":
        if RUN_RE.search(message) or TESTS_RE.search(message):
            return None  # VM tools are not available for documents.
        if not any(o.name == "doc_search" for o in turn):
            query = " ".join(stems(message)[:5]) or message[:100]
            return "doc_search", {"query": query}
        return None
    if "app_deploy" in tools and not SCENARIO_RE.search(message):
        launch = next((o for o in turn if o.name == "app_deploy"), None)
        if launch is None and (ctx.get("sandbox_status") == "stopped" or LAUNCH_RE.search(message)):
            return "app_deploy", {}
        if launch is not None and launch.result.get("status") != "deployed":
            return None
    if SCENARIO_RE.search(message) and "draft_scenario" in tools:
        if any(o.name == "draft_scenario" for o in turn):
            return None
        draft = _scenario_from(history)
        return ("draft_scenario", draft) if draft else None
    if _double_registration(ctx):
        grep, keyword, method, path = route_hint("регистрация") or ("register", "regist", "POST", "/register")
        searches = [o for o in turn if o.name == "repo_search"]
        if not searches:
            return "repo_search", {"pattern": grep}
        found_method, found_path, _ = find_route(searches, keyword, method)
        path = found_path or path
        posts = [o for o in turn if o.name == "app_http_request"]
        if len(posts) < 2:
            emails = EMAIL_RE.findall(message)
            email = emails[0] if emails else f"chat.{str(ctx.get('run_id', 'x'))[:8]}@example.com"
            return "app_http_request", {
                "method": found_method or method,
                "path": path,
                "json_body": {"email": email, "password": "Synthetic-Passw0rd!"},
            }
        if not any(o.name == "app_logs" for o in turn):
            return "app_logs", {"tail": 20}
        return None
    if TESTS_RE.search(message) and RUN_RE.search(message):
        return None if any(o.name == "app_run_tests" for o in turn) else ("app_run_tests", {})
    if any(o.name == "app_deploy" for o in turn):
        return None
    if LOGS_RE.search(message):
        return None if any(o.name == "app_logs" for o in turn) else ("app_logs", {"tail": 50})
    if "report_read" in tools and not any(o.name == "report_read" for o in turn):
        return "report_read", {}
    return None


def _scenario_from(history: list[Observation]) -> dict[str, Any] | None:
    http = [o for o in history if o.name == "app_http_request" and o.ok]
    if not http:
        return None
    last_path = http[-1].args.get("path")
    related = [o for o in http if o.args.get("path") == last_path][-2:]
    statuses = [str(o.result.get("status")) for o in related]
    method = related[-1].args.get("method", "POST")
    steps = [f"{method} {last_path} с синтетическими данными (email, пароль)"]
    if len(related) > 1:
        steps.append(f"Повторить {method} {last_path} с тем же email")
    expected = " , затем ".join(statuses) if len(statuses) > 1 else statuses[0]
    return {
        "title": f"Повторный {method} {last_path} с тем же email" if len(related) > 1 else f"{method} {last_path}",
        "conditions": "Приложение развёрнуто; тестовый email ещё не зарегистрирован",
        "steps": steps,
        "expected": f"Статусы ответов: {expected.replace(' ,', ',')}",
        "evidence_ids": [eid for o in related for eid in o.evidence_ids],
    }


def final_text(ctx: dict[str, Any], turn: list[Observation]) -> str:
    message = _message(ctx)
    unavailable = [o for o in turn if o.unavailable]
    if unavailable:
        return (
            f"Не удалось выполнить проверку: {unavailable[0].error}. "
            "Результат не получен, повторите запрос, когда песочница будет готова."
        )
    if ctx.get("submission_format") == "file":
        if RUN_RE.search(message) or TESTS_RE.search(message):
            return (
                "Эта работа сдана документом: запуск приложения и тестов для неё недоступен, "
                "инструменты виртуальной машины отключены. Могу ответить по тексту документа "
                "со ссылками на страницы."
            )
        search = next((o for o in turn if o.name == "doc_search"), None)
        matches = search.result.get("matches", []) if search and search.ok else []
        if not matches:
            return "В документе не нашёл фрагментов по этому вопросу — подтверждения нет."
        lines = [f"- {m['ref']}: {m['excerpt'][:160]}" for m in matches[:3]]
        return "Нашёл в документе:\n" + "\n".join(lines)
    draft = next((o for o in turn if o.name == "draft_scenario"), None)
    if draft is not None:
        if draft.ok:
            return (
                f"Подготовил черновик сценария «{draft.result.get('title')}». "
                "Он появится в проверках задания только после вашего утверждения."
            )
        return f"Черновик сценария не создан: {draft.error}"
    if SCENARIO_RE.search(message):
        return "Пока нет выполненной проверки, которую можно оформить в сценарий."
    launch = next((o for o in turn if o.name == "app_deploy" and o.ok), None)
    prefix = ""
    if launch is not None:
        version = launch.result.get("version")
        if launch.result.get("status") != "deployed":
            return (
                f"Запуск выбранной работы (попытка {launch.result.get('attempt_number')}, {version}) не удался: "
                f"{launch.result.get('reason')}. Журнал сборки:\n{launch.result.get('log_tail')}"
            )
        prefix = (
            f"Запустил выбранную работу на сервере: попытка {launch.result.get('attempt_number')}, {version}, "
            f"сервисы: {', '.join(launch.result.get('services') or [])}.\n"
        )
    http = [o for o in turn if o.name == "app_http_request" and o.ok]
    if http:
        lines = [
            f"{i}. {o.args.get('method')} {o.args.get('path')} → {o.result.get('status')}"
            for i, o in enumerate(http, start=1)
        ]
        text = "Выполнил новую проверку (это свежий прогон, не данные автопроверки):\n" + "\n".join(lines)
        logs = next((o for o in turn if o.name == "app_logs" and o.ok), None)
        if logs is not None and logs.evidence:
            text += f"\nЖурнал: {logs.evidence[0]['ref']}."
        searches = [o for o in turn if o.name == "repo_search"]
        keyword = str(http[0].args.get("path", "")).strip("/").split("/")[0][:6]
        handler = find_route(searches, keyword, None)[2] or next(
            (e["ref"] for o in searches for e in o.evidence[:1]), None
        )
        if handler:
            text += f"\nОбработчик: {handler}."
        statuses = {str(o.result.get("status")) for o in http}
        related = [r for r in ctx.get("requirements") or [] if any(code in str(r.get("text")) for code in statuses)]
        if related:
            text += "\nПункты задания: " + "; ".join(f"«{r.get('text')}»" for r in related) + "."
        return prefix + text
    if prefix:
        return prefix.strip()
    tests = next((o for o in turn if o.name == "app_run_tests"), None)
    if tests is not None:
        if tests.ok:
            return f"Тесты: {tests.result.get('summary')} (exit {tests.result.get('exit_code')})."
        return f"Тесты запустить не удалось: {tests.error}"
    logs = next((o for o in turn if o.name == "app_logs" and o.ok), None)
    if logs is not None:
        return "Последние строки журнала:\n" + str(logs.result.get("lines", ""))[-600:]
    report = next((o for o in turn if o.name == "report_read"), None)
    if report is not None and report.result.get("available"):
        reqs = report.result.get("requirements", [])
        bad = [r for r in reqs if r.get("status") != "passed"]
        text = (
            f"По сохранённому отчёту автопроверки выполнено {report.result.get('requirements_passed')} "
            f"из {report.result.get('requirements_total')} требований."
        )
        if bad:
            text += " Проблемы: " + "; ".join(r.get("explanation", "") for r in bad[:3])
        return text
    if report is not None:
        return "Отчёта автопроверки по этой сдаче нет. Могу выполнить проверку инструментами."
    return "Уточните, что проверить: могу прочитать код, выполнить HTTP-запросы или запустить тесты."
