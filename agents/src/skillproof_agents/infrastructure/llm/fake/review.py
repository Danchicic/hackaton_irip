"""Fake ReviewAgent behaviour: plans tool calls per requirement and judges by their results."""

import re
from typing import Any, Literal

from skillproof_agents.application.documents.search import stems
from skillproof_agents.infrastructure.llm.fake.common import (
    Observation,
    evidence_for,
    find_route,
    http_codes,
    route_hint,
    short_hash,
)

Kind = Literal["secret", "http", "tests", "generic"]
SECRET_RE = re.compile(r"хеш|hash|парол|password|секрет|secret|токен", re.IGNORECASE)
NO_AUTH_RE = re.compile(r"без\s+(авторизац|токен|аутентиф)|неавториз", re.IGNORECASE)
REPEAT_RE = re.compile(r"повтор|дважды|ещё раз|существующ", re.IGNORECASE)
RUNTIME_RE = re.compile(r"возвращ|статус|запуск|запрос|ответ", re.IGNORECASE)
HASH_KEYS_RE = re.compile(r"hash|password", re.IGNORECASE)


def classify(text: str) -> Kind:
    if SECRET_RE.search(text) and not http_codes(text):
        return "secret"
    if http_codes(text) and route_hint(text):
        return "http"
    if re.search(r"тест|покрыт", text, re.IGNORECASE):
        return "tests"
    return "generic"


def _requirement_text(ctx: dict[str, Any]) -> str:
    requirement = ctx.get("requirement") or {}
    return f"{requirement.get('text', '')} {requirement.get('check_hint') or ''}"


def synthetic_credentials(seed: str) -> dict[str, str]:
    return {"email": f"review.{short_hash(seed)}@example.com", "password": "Synthetic-Passw0rd!"}


def next_action(ctx: dict[str, Any], obs: list[Observation], tools: list[str]) -> tuple[str, dict[str, Any]] | None:
    text = _requirement_text(ctx)
    if ctx.get("submission_format") == "file":
        if "doc_search" in tools and not any(o.name == "doc_search" for o in obs):
            query = " ".join(s for s in stems(ctx["requirement"]["text"]) if not s.isdigit())[:200]
            return "doc_search", {"query": query or ctx["requirement"]["text"][:200]}
        return None
    if any(o.unavailable for o in obs):
        return None
    kind = classify(text)
    requirement_id = str(ctx["requirement"]["id"])
    if kind == "tests":
        tests = (ctx.get("survey") or {}).get("tests") or {}
        if not tests.get("evidence_ids") and not any(o.name == "app_run_tests" for o in obs):
            return "app_run_tests", {}
        return None
    if kind == "generic":
        if not any(o.name == "repo_search" for o in obs):
            words = [w for w in re.findall(r"[A-Za-z_]{4,}", text)] or stems(text)[:3]
            return "repo_search", {"pattern": "|".join(words[:3]) or "README"}
        return None

    hint = route_hint(text) or (route_hint("регистрация") if kind == "secret" else None)
    if hint is None:
        return None
    grep, keyword, default_method, default_path = hint
    searches = [o for o in obs if o.name == "repo_search"]
    if not any(o.args.get("pattern") == grep for o in searches):
        return "repo_search", {"pattern": grep}
    method, path, _ = find_route(searches, keyword, default_method)
    method, path = method or default_method, path or default_path
    http_calls = [o for o in obs if o.name == "app_http_request" and o.args.get("path") == path]
    body = synthetic_credentials(requirement_id)
    if kind == "secret":
        if not http_calls:
            return "app_http_request", {"method": method, "path": path, "json_body": body}
        if not any(o.args.get("pattern", "").startswith("password_hash") for o in searches):
            return "repo_search", {"pattern": "password_hash|hashed_password|passwordHash"}
        return None
    if NO_AUTH_RE.search(text):
        if not http_calls:
            return "app_http_request", {"method": "GET" if method == "GET" else method, "path": path}
        return None
    needed = 2 if REPEAT_RE.search(text) else 1
    if len(http_calls) < needed:
        args: dict[str, Any] = {"method": method, "path": path}
        if method in ("POST", "PUT", "PATCH"):
            args["json_body"] = body
        return "app_http_request", args
    return None


def verdict(ctx: dict[str, Any], obs: list[Observation]) -> dict[str, Any]:
    text = _requirement_text(ctx)
    requirement_text = ctx["requirement"]["text"]
    if any(o.unavailable for o in obs):
        failed = next(o for o in obs if o.unavailable)
        return {
            "status": "not_checked",
            "explanation": f"Инструмент {failed.name} недоступен: {failed.error}",
            "evidence_ids": [],
            "assumptions": [],
        }
    if ctx.get("submission_format") == "file":
        return _document_verdict(requirement_text, obs)
    kind = classify(text)
    if kind == "tests":
        return _tests_verdict(ctx, text, obs)
    if kind == "generic":
        ids = evidence_for(obs, "repo_search")
        if ids:
            return {
                "status": "passed",
                "explanation": "В коде найдена реализация, относящаяся к требованию.",
                "evidence_ids": ids[:3],
                "assumptions": ["Соответствие определено по поиску в коде, без запуска"],
            }
        return {
            "status": "failed",
            "explanation": "В коде репозитория не найдено реализации этого требования.",
            "evidence_ids": [],
            "assumptions": [],
        }
    http_obs = [o for o in obs if o.name == "app_http_request" and o.ok]
    route_refs = evidence_for([o for o in obs if o.name == "repo_search"], "repo_search")[:1]
    if not http_obs:
        return {
            "status": "not_checked",
            "explanation": "Не удалось выполнить HTTP-запрос к приложению.",
            "evidence_ids": route_refs,
            "assumptions": [],
        }
    if kind == "secret":
        leaked = [k for o in http_obs for k in o.result.get("masked_keys", []) if HASH_KEYS_RE.search(k)]
        handler = [
            eid
            for o in obs
            if o.name == "repo_search" and o.args.get("pattern", "").startswith("password_hash")
            for eid in o.evidence_ids[:1]
        ]
        first = http_obs[0]
        if leaked:
            where = next(
                (
                    e["ref"]
                    for o in obs
                    if o.name == "repo_search" and o.args.get("pattern", "").startswith("password_hash")
                    for e in o.evidence[:1]
                ),
                "обработчик не найден",
            )
            return {
                "status": "failed",
                "explanation": (
                    f"Ответ {first.args.get('method')} {first.args.get('path')} содержит поле "
                    f"{', '.join(sorted(set(leaked)))} (значение скрыто). Источник в коде: {where}."
                ),
                "evidence_ids": [*first.evidence_ids, *handler],
                "assumptions": [],
            }
        return {
            "status": "passed",
            "explanation": (
                f"В ответе {first.args.get('method')} {first.args.get('path')} нет полей с паролем или хешем."
            ),
            "evidence_ids": first.evidence_ids,
            "assumptions": [],
        }
    expected = http_codes(requirement_text)[0]
    actual_obs = http_obs[-1]
    actual = int(actual_obs.result.get("status", 0))
    request = f"{actual_obs.args.get('method')} {actual_obs.args.get('path')}"
    note = " (повторный запрос с теми же данными)" if len(http_obs) > 1 else ""
    ids = [eid for o in http_obs for eid in o.evidence_ids] + route_refs
    if actual == expected:
        return {
            "status": "passed",
            "explanation": f"{request}{note} вернул {actual}, как требуется.",
            "evidence_ids": ids,
            "assumptions": [],
        }
    return {
        "status": "failed",
        "explanation": f"{request}{note}: ожидался {expected}, фактически {actual}.",
        "evidence_ids": ids,
        "assumptions": [],
    }


def _tests_verdict(ctx: dict[str, Any], text: str, obs: list[Observation]) -> dict[str, Any]:
    tests = (ctx.get("survey") or {}).get("tests") or {}
    run = next((o for o in obs if o.name == "app_run_tests" and o.ok), None)
    if run is not None:
        tests = {**run.result, "evidence_ids": run.evidence_ids}
    if not tests.get("evidence_ids"):
        return {
            "status": "not_checked",
            "explanation": "Тесты не удалось запустить.",
            "evidence_ids": [],
            "assumptions": [],
        }
    threshold = re.search(r"(\d{1,3})\s*%", text)
    coverage = tests.get("coverage")
    if not tests.get("passed"):
        return {
            "status": "failed",
            "explanation": f"Тесты не проходят: {tests.get('summary')}.",
            "evidence_ids": tests["evidence_ids"],
            "assumptions": [],
        }
    if threshold and (coverage is None or coverage < int(threshold.group(1))):
        return {
            "status": "failed",
            "explanation": f"Покрытие {coverage}% ниже требуемых {threshold.group(1)}%.",
            "evidence_ids": tests["evidence_ids"],
            "assumptions": [],
        }
    suffix = f", покрытие {coverage:g}%" if coverage is not None else ""
    return {
        "status": "passed",
        "explanation": f"Тесты проходят: {tests.get('summary')}{suffix}.",
        "evidence_ids": tests["evidence_ids"],
        "assumptions": [],
    }


def _document_verdict(requirement_text: str, obs: list[Observation]) -> dict[str, Any]:
    search = next((o for o in obs if o.name == "doc_search" and o.ok), None)
    matches = search.result.get("matches", []) if search else []
    ids = search.evidence_ids if search else []
    if RUNTIME_RE.search(requirement_text) and http_codes(requirement_text):
        where = f" ({matches[0]['ref']})" if matches else ""
        return {
            "status": "not_checked",
            "explanation": (
                f"В документе есть только описание автора{where}; результат запуска программы "
                "по документу не подтверждается."
            ),
            "evidence_ids": ids[:2],
            "assumptions": [],
        }
    if matches:
        return {
            "status": "passed",
            "explanation": f"Требование раскрыто в документе: {matches[0]['ref']}.",
            "evidence_ids": ids[:3],
            "assumptions": [],
        }
    return {
        "status": "failed",
        "explanation": "В документе не найдено фрагментов, раскрывающих требование.",
        "evidence_ids": [],
        "assumptions": [],
    }


def individual_questions(ctx: dict[str, Any]) -> dict[str, Any]:
    count = int(ctx.get("count") or 3)
    existing = set(ctx.get("existing_questions") or [])
    requirements = ctx.get("requirements") or []
    ordered = sorted(
        requirements, key=lambda r: {"failed": 0, "not_checked": 1, "passed": 2}.get(r.get("status") or "", 3)
    )
    templates = {
        "failed": (
            "Проверка показала проблему с требованием «{t}». Почему так получилось и как бы вы это исправили?",
            "Студент называет причину расхождения, показывает место в коде и предлагает исправление.",
        ),
        "not_checked": (
            "Требование «{t}» автоматически не проверено. Покажите, как вы сами убедились, что оно выполнено.",
            "Студент демонстрирует выполнение требования вручную и объясняет способ проверки.",
        ),
        "passed": (
            "Объясните, как ваша реализация обеспечивает требование «{t}». Где это в коде?",
            "Студент указывает обработчик или модуль и объясняет логику, приводящую к нужному результату.",
        ),
    }
    alt = (
        "Какие граничные случаи требования «{t}» вы учли и как их проверить?",
        "Студент перечисляет граничные случаи и способ их проверки тестом или запросом.",
    )
    questions: list[dict[str, Any]] = []
    for round_ in range(3):
        for requirement in ordered:
            if len(questions) >= count:
                break
            status = requirement.get("status") or "not_checked"
            text_t, answer = templates.get(status, alt) if round_ == 0 else alt
            if round_ == 2:
                text_t = "Что изменится в поведении, если убрать реализацию требования «{t}»?"
                answer = "Студент описывает последствия и какой тест это обнаружит."
            text = text_t.format(t=requirement["text"])
            if text in existing or any(q["text"] == text for q in questions):
                continue
            evidence = requirement.get("evidence") or []
            basis = f"{requirement.get('explanation') or 'Результат проверки'}" + (
                f" Подтверждение: {evidence[0]['ref']}." if evidence else ""
            )
            questions.append(
                {"text": text, "basis": basis.strip(), "reference_answer": answer, "requirement_id": requirement["id"]}
            )
    return {"questions": questions}


def student_feedback(ctx: dict[str, Any]) -> dict[str, Any]:
    items = []
    for requirement in ctx.get("requirements") or []:
        if requirement.get("status") == "failed":
            text = (
                f"Требование «{requirement['text']}» по результатам проверки не выполнено. "
                "Сравните фактическое поведение приложения с условием задания и проверьте соответствующий участок."
            )
        else:
            text = (
                f"Требование «{requirement['text']}» не удалось подтвердить. "
                "Убедитесь, что оно реализовано и его можно проверить."
            )
        items.append({"requirement_id": requirement["id"], "text": text})
    return {"items": items}


def teacher_summary(ctx: dict[str, Any]) -> str:
    requirements = ctx.get("requirements") or []
    passed = [r for r in requirements if r.get("status") == "passed"]
    failed = [r for r in requirements if r.get("status") == "failed"]
    unchecked = [r for r in requirements if r.get("status") == "not_checked"]
    parts = [f"Выполнено {len(passed)} из {len(requirements)} требований."]
    if failed:
        parts.append(
            "Не выполнено: "
            + "; ".join(f"«{r['text']}» — {str(r.get('explanation') or '').rstrip('.')}" for r in failed)
            + "."
        )
    if unchecked:
        parts.append("Не проверено: " + "; ".join(f"«{r['text']}»" for r in unchecked) + ".")
    tests = ctx.get("tests") or {}
    if tests.get("summary"):
        parts.append(f"Тесты: {tests['summary']}.")
    elif tests.get("error"):
        parts.append(f"Тесты не запущены: {str(tests['error']).rstrip('.')}.")
    if ctx.get("partial_reason"):
        parts.append(f"Отчёт частичный: {ctx['partial_reason']}.")
    return " ".join(parts)
