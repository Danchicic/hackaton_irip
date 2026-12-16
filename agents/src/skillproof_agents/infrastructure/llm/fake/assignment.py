"""Fake AssignmentAgent behaviour: extracts requirements from methodology and memory."""

import re
from dataclasses import dataclass, field
from typing import Any

from skillproof_agents.infrastructure.documents.parser import heading_level
from skillproof_agents.infrastructure.llm.fake.common import (
    STATUS_CLAUSE_RE,
    Observation,
    capitalize,
    http_codes,
    similarity,
)

REQUIREMENT_MARKERS = re.compile(
    r"(долж\w+|необходимо|требуется|нужно|обязан\w*|следует|обязательно|запрещ\w+|не\s+допуска\w+)",
    re.IGNORECASE,
)
SUBJECT_PREFIX = re.compile(
    r"^(сервис|приложение|программа|api|система|студент|работа|решение|бэкенд|backend)\s+"
    r"(долж\w+|обязан\w*|следует)\s+",
    re.IGNORECASE,
)
EDIT_RE = re.compile(
    r"(?:измени|исправь|замени|переформулируй|обнови)\w*\s+(?:требовани\w*|пункт\w*)\s*№?\s*(\d+)\s*[:—–-]\s*(.+)",
    re.IGNORECASE | re.DOTALL,
)
REMOVE_RE = re.compile(r"(?:удали|убери)\w*\s+(?:требовани\w*|пункт\w*)\s*№?\s*(\d+)", re.IGNORECASE)
ADD_RE = re.compile(r"добав\w*\s+(?:требовани\w*|пункт\w*)?\s*[:—–-]\s*(.+)", re.IGNORECASE | re.DOTALL)
HINT_RE = re.compile(
    r"(?:для\s+)?(?:требовани\w*|пункт\w*)\s*№?\s*(\d+)\s+провер\w*\s*(?:так|через|как)?\s*[:—–-]?\s*(.+)",
    re.IGNORECASE | re.DOTALL,
)
DISTRACTOR_CODES = [200, 201, 204, 400, 401, 403, 404, 409, 422, 500]
# Operations that create, change or delete data; a teacher's "добавь требование:" command itself does not count.
WRITE_RE = re.compile(
    r"(созда|добавлен|запис|регистр|брон|удал|измен|обнов|отклон|отказ|переполн|\b(post|put|patch|delete)\b)",
    re.IGNORECASE,
)
READ_MEANS_RE = re.compile(r"(список|получ|просмотр|\bget\b|состав)", re.IGNORECASE)
STOP_RE = re.compile(r"(больше не предлагай|не предлагай больше|впредь не)", re.IGNORECASE)
HERE_RE = re.compile(r"(только (в этой|здесь)|в этой работе не|здесь не нужн)", re.IGNORECASE)
REFUSE_RE = re.compile(r"(\bне (сравнивай|нужно сравн|надо сравн)|без сравнения|убери сравнение)", re.IGNORECASE)
RESUME_RE = re.compile(r"(продолжай предлагать|снова предлагай)", re.IGNORECASE)
STATE_HINT = "Сравнить состояние до и после отклонённого запроса"


@dataclass(slots=True)
class Candidate:
    text: str
    check_hint: str
    sources: list[dict[str, Any]] = field(default_factory=list)


def check_hint_for(text: str) -> str:
    codes = http_codes(text)
    lowered = text.lower()
    if codes:
        return f"HTTP-запрос к приложению: ожидается статус {codes[0]}"
    if re.search(r"хеш|парол|password|секрет|токен", lowered):
        return "Проверить тела ответов API: поле с секретом отсутствует"
    if "тест" in lowered or "покрыт" in lowered:
        return "Запустить тесты проекта с покрытием"
    return "Проверить по коду репозитория и запуску приложения"


def _unwrap(text: str) -> str:
    """Join soft line wraps from PDF extraction, keeping headings on their own lines."""
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            lines.append("")
            continue
        if lines and lines[-1] and not lines[-1].endswith((".", ";", ":", "!", "?")) and not heading_level(lines[-1]):
            lines[-1] = f"{lines[-1]} {stripped}"
        else:
            lines.append(stripped)
    return "\n".join(lines)


def extract_requirements(text: str) -> list[str]:
    found: list[str] = []
    for raw in re.split(r"(?<=[.;!?])\s+|\n+", _unwrap(text)):
        sentence = raw.strip(" -•*\t")
        if len(sentence) < 12:
            continue
        clauses = STATUS_CLAUSE_RE.findall(sentence)
        if len(clauses) >= 2:
            for code, prep, rest in clauses:
                found.append(f"Возвращать {code} {prep.lower()} {rest.strip().rstrip('.')}")
            continue
        if not REQUIREMENT_MARKERS.search(sentence):
            continue
        cleaned = SUBJECT_PREFIX.sub("", sentence).rstrip(".;")
        found.append(capitalize(cleaned))
    return found


def _merge(candidates: list[Candidate], candidate: Candidate) -> None:
    for existing in candidates:
        if similarity(existing.text, candidate.text) >= 0.5:
            for source in candidate.sources:
                if source not in existing.sources:
                    existing.sources.append(source)
            return
    candidates.append(candidate)


def _explicit_ops(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    message = ctx.get("teacher_message") or ""
    requirements = ctx.get("draft", {}).get("requirements", [])
    by_position = {r["position"]: r for r in requirements}
    chat_source = {"kind": "chat", "ref": ctx.get("message_ref"), "label": "Сообщение преподавателя"}
    ops: list[dict[str, Any]] = []
    if match := EDIT_RE.search(message):
        target = by_position.get(int(match.group(1)))
        if target:
            new_text = capitalize(match.group(2).strip().rstrip("."))
            ops.append(
                {
                    "op": "update",
                    "requirement_id": target["id"],
                    "text": new_text,
                    "check_hint": check_hint_for(new_text),
                    "sources": [*target.get("sources", []), chat_source],
                    "reason": "Правка по просьбе преподавателя",
                }
            )
    elif match := HINT_RE.search(message):
        target = by_position.get(int(match.group(1)))
        if target:
            ops.append(
                {
                    "op": "update",
                    "requirement_id": target["id"],
                    "check_hint": capitalize(match.group(2).strip().rstrip(".")),
                    "reason": "Подсказка преподавателя о способе проверки",
                }
            )
    for match in REMOVE_RE.finditer(message):
        target = by_position.get(int(match.group(1)))
        if target:
            ops.append({"op": "remove", "requirement_id": target["id"], "reason": "По просьбе преподавателя"})
    if match := ADD_RE.search(message):
        text = capitalize(match.group(1).strip().rstrip("."))
        ops.append({"op": "add", "text": text, "check_hint": check_hint_for(text), "sources": [chat_source]})
    return ops


def next_action(ctx: dict[str, Any], obs: list[Observation], tools: list[str]) -> tuple[str, dict[str, Any]] | None:
    if ctx.get("task") == "assignment_questions" or _explicit_ops(ctx):
        return None
    if "doc_read" in tools and ctx.get("methodology"):
        read = {o.args.get("section_id") for o in obs if o.name == "doc_read"}
        for section in ctx["methodology"].get("outline", [])[:12]:
            if section["id"] not in read:
                return "doc_read", {"section_id": section["id"]}
    if "memory_search" in tools and not any(o.name == "memory_search" for o in obs):
        query = (ctx.get("teacher_message") or "требования к работе")[:200]
        return "memory_search", {"query": query, "limit": 5}
    return None


def select_preferences(ctx: dict[str, Any]) -> dict[str, Any]:
    """Fake relevance check: a state-preservation preference needs an operation that changes data."""
    message = ctx.get("teacher_message") or ""
    if match := ADD_RE.search(message):
        message = match.group(1)
    methodology = ctx.get("methodology") or {}
    material = " ".join(
        [
            message,
            *(f"{r['text']} {r.get('check_hint') or ''}" for r in ctx.get("draft") or []),
            methodology.get("excerpt") or "",
        ]
    )
    changes_state = bool(WRITE_RE.search(material))
    means = READ_MEANS_RE.search(material)
    items = []
    for preference in ctx.get("teacher_preferences") or []:
        needs_write = bool(preference.get("requires_state_change"))
        applies = changes_state or not needs_write
        items.append(
            {
                "ref": preference["ref"],
                "applies": applies,
                "operation": message.strip()[:120] if applies else None,
                "check_means": means.group(1) if means else None,
                "requires_state_change": needs_write,
                "operation_changes_state": changes_state,
                "reason": "есть операция, которая изменяет данные" if applies else "задание только читает данные",
            }
        )
    return {"changes_state": changes_state, "items": items}


def _preference_feedback(ctx: dict[str, Any]) -> list[dict[str, Any]]:
    message = ctx.get("teacher_message") or ""
    talked_about = [
        p["ref"] for p in [*(ctx.get("teacher_preferences") or []), *(ctx.get("applied_preferences") or [])]
    ]
    disputed = [p["ref"] for p in ctx.get("disputed_preferences") or []]
    if STOP_RE.search(message):
        return [{"ref": ref, "decision": "stop_future"} for ref in [*talked_about, *disputed]]
    if HERE_RE.search(message):
        return [{"ref": ref, "decision": "only_here"} for ref in [*talked_about, *disputed]]
    if RESUME_RE.search(message):
        return [{"ref": ref, "decision": "resume"} for ref in disputed]
    if REFUSE_RE.search(message):
        return [{"ref": ref, "decision": "unclear"} for ref in talked_about]
    return []


def _refusal_proposal(ctx: dict[str, Any], feedback: list[dict[str, Any]]) -> dict[str, Any]:
    decisions = {f["decision"] for f in feedback}
    declined = {f["ref"].split("@")[0] for f in feedback if f["decision"] in ("only_here", "unclear")}
    ops: list[dict[str, Any]] = []
    for requirement in ctx.get("draft", {}).get("requirements", []):
        mine = [
            s
            for s in requirement.get("sources", [])
            if s["kind"] == "profile" and s.get("ref", "").split("@")[0] in declined
        ]
        if not mine:
            continue
        rest = [s for s in requirement.get("sources", []) if s not in mine]
        if not rest:
            ops.append({"op": "remove", "requirement_id": requirement["id"], "reason": "Отказ преподавателя"})
            continue
        hint = (requirement.get("check_hint") or "").replace(STATE_HINT, "").strip(" .") or None
        ops.append(
            {
                "op": "update",
                "requirement_id": requirement["id"],
                "text": requirement["text"],
                "check_hint": hint,
                "sources": rest,
                "reason": "Отказ преподавателя от предложения профиля в этой работе",
            }
        )
    if "unclear" in decisions:
        message = "Убрал сравнение состояния. Не применять его только в этой работе или больше не предлагать в новых?"
    elif "stop_future" in decisions:
        message = "Хорошо, больше не буду предлагать это в новых заданиях."
    elif "resume" in decisions:
        message = "Хорошо, снова буду предлагать этот подход."
    else:
        message = "Хорошо, в этой работе это не предлагаю."
    return {
        "message": message,
        "requirement_ops": ops,
        "questions": [],
        "conflicts": [],
        "preference_feedback": feedback,
    }


def proposal(ctx: dict[str, Any], obs: list[Observation]) -> dict[str, Any]:
    if ctx.get("task") == "assignment_questions":
        return _questions_proposal(ctx)
    feedback = _preference_feedback(ctx)
    if feedback:
        return _refusal_proposal(ctx, feedback)
    ops = _explicit_ops(ctx)
    if ops:
        _apply_preferences(ctx, ops)
        names = {"update": "обновил", "remove": "удалил", "add": "добавил"}
        summary = ", ".join(sorted({names[o["op"]] for o in ops}))
        return {
            "message": f"Готово: {summary} по вашей просьбе. Остальные требования не менял.",
            "requirement_ops": ops,
            "questions": [],
            "conflicts": [],
        }
    candidates: list[Candidate] = []
    sections = {s["id"]: s for s in (ctx.get("methodology") or {}).get("outline", [])}
    for o in obs:
        if o.name != "doc_read" or not o.ok:
            continue
        section_id = o.args.get("section_id") or "p1"
        title = o.result.get("title") or sections.get(section_id, {}).get("title") or "методичка"
        label = f"Методичка, {o.result.get('ref') or title}"
        for text in extract_requirements(o.result.get("text", "")):
            _merge(
                candidates,
                Candidate(text, check_hint_for(text), [{"kind": "methodology", "ref": section_id, "label": label}]),
            )
    rules: dict[str, str] = {r["rule_id"]: r["text"] for r in ctx.get("memory_rules") or []}
    for o in obs:
        if o.name == "memory_search" and o.ok:
            rules.update({r["rule_id"]: r["text"] for r in o.result.get("rules", [])})
    if (ctx.get("sources") or {}).get("memory"):
        for rule_id, text in rules.items():
            _merge(
                candidates,
                Candidate(
                    capitalize(text.rstrip(".")),
                    check_hint_for(text),
                    [{"kind": "memory", "ref": rule_id, "label": "Правило из прошлых заданий"}],
                ),
            )

    draft = ctx.get("draft", {}).get("requirements", [])
    ops = []
    added = {"methodology": 0, "memory": 0}
    for candidate in candidates:
        twin = next((r for r in draft if similarity(r["text"], candidate.text) >= 0.5), None)
        if twin is None:
            ops.append(
                {"op": "add", "text": candidate.text, "check_hint": candidate.check_hint, "sources": candidate.sources}
            )
            for kind in {s["kind"] for s in candidate.sources}:
                added[kind] = added.get(kind, 0) + 1
            continue
        missing = [s for s in candidate.sources if s not in twin.get("sources", [])]
        if missing and not twin.get("manual"):
            ops.append(
                {
                    "op": "update",
                    "requirement_id": twin["id"],
                    "sources": [*twin.get("sources", []), *missing],
                    "reason": "Повтор: добавлен источник",
                }
            )
    _apply_preferences(ctx, ops)
    conflicts = _conflicts(ops, draft)
    new_count = sum(1 for o in ops if o["op"] == "add")
    parts = [f"Предлагаю {new_count} новых требований"]
    if added.get("methodology"):
        parts.append(f"из методички — {added['methodology']}")
    if added.get("memory"):
        parts.append(f"из ваших правил — {added['memory']}")
    message = ", ".join(parts) + "."
    if any(o["op"] == "update" for o in ops):
        message += " Повторы объединил с существующими пунктами, указав источники."
    if not (ctx.get("sources") or {}).get("memory"):
        message += " Память выключена, правила профиля не использовал."
    if conflicts:
        message += " Есть противоречия, нужно ваше решение."
    if not ops:
        message = "Новых требований в источниках не нашёл, черновик без изменений."
    return {"message": message, "requirement_ops": ops, "questions": [], "conflicts": conflicts}


_REFUSAL = re.compile(r"(отказ|отклон|запрещ|переполн|повторн|уже заня|занят)", re.IGNORECASE)


def _apply_preferences(ctx: dict[str, Any], ops: list[dict[str, Any]]) -> None:
    """Applies a state-preservation preference to new points about a refused operation (fake stand-in)."""
    for preference in ctx.get("teacher_preferences") or []:
        for op in ops:
            if op["op"] != "add" or not _REFUSAL.search(op["text"]):
                continue
            hint = (op.get("check_hint") or "").rstrip(".")
            op["check_hint"] = (hint + ". " if hint else "") + STATE_HINT
            op["sources"] = [
                *op["sources"],
                {"kind": "profile", "ref": preference["ref"], "label": "сравнить состояние до и после отказа"},
            ]
            break


def _conflicts(ops: list[dict[str, Any]], draft: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[tuple[str, str]] = [(r["id"], r["text"]) for r in draft]
    new_index = 0
    for op in ops:
        if op["op"] == "add":
            new_index += 1
            items.append((f"new-{new_index}", op["text"]))
    conflicts = []
    for i, (id_a, text_a) in enumerate(items):
        for id_b, text_b in items[i + 1 :]:
            codes_a, codes_b = set(http_codes(text_a)), set(http_codes(text_b))
            if not codes_a or not codes_b or codes_a == codes_b:
                continue
            stripped_a = re.sub(r"\d{3}", "", text_a)
            stripped_b = re.sub(r"\d{3}", "", text_b)
            if similarity(stripped_a, stripped_b) >= 0.85:
                conflicts.append(
                    {
                        "requirement_ids": [id_a, id_b],
                        "description": f"Разные статусы для одного случая: «{text_a}» и «{text_b}»",
                        "question": "Какой статус считать правильным?",
                    }
                )
    return conflicts


def _questions_proposal(ctx: dict[str, Any]) -> dict[str, Any]:
    request = ctx.get("questions_request") or {}
    kind = request.get("kind") or "open"
    count = int(request.get("count") or 3)
    requirements = ctx.get("draft", {}).get("requirements", [])
    existing = {q["text"] for q in ctx.get("draft", {}).get("questions", [])}
    texts = (
        [r["text"] for r in requirements]
        or [s["title"] for s in (ctx.get("methodology") or {}).get("outline", [])]
        or ["Основная функциональность работы"]
    )
    questions: list[dict[str, Any]] = []
    variant = 0
    while len(questions) < count and variant < count * 4:
        text = texts[variant % len(texts)]
        round_ = variant // len(texts)
        variant += 1
        question = (
            _open_question(text, round_)
            if kind == "open"
            else _closed_question(text, round_, len(existing) + len(questions) + 1)
        )
        if question["text"] in existing or any(q["text"] == question["text"] for q in questions):
            continue
        questions.append(question)
    noun = "открытых" if kind == "open" else "закрытых"
    return {
        "message": f"Подготовил {len(questions)} {noun} вопросов по текущим требованиям.",
        "requirement_ops": [],
        "questions": questions,
        "conflicts": [],
    }


def _open_question(requirement: str, round_: int) -> dict[str, Any]:
    templates = [
        "Как в вашей работе выполнено требование «{r}»? Покажите место в коде.",
        "Как проверить требование «{r}» и какой результат вы ожидаете?",
        "Что произойдёт, если требование «{r}» нарушить? Как это обнаружить?",
    ]
    text = templates[round_ % len(templates)].format(r=requirement)
    return {
        "kind": "open",
        "text": text,
        "options": [],
        "correct_option": None,
        "reference_answer": f"Студент показывает реализацию и объясняет проверку: {requirement}.",
    }


def _closed_question(requirement: str, round_: int, number: int) -> dict[str, Any]:
    codes = http_codes(requirement)
    if codes:
        correct = str(codes[0])
        distractors = [str(c) for c in DISTRACTOR_CODES if c != codes[0]]
        offset = (round_ * 3 + len(requirement)) % len(distractors)
        options = [correct, *[distractors[(offset + i) % len(distractors)] for i in range(3)]]
        options = sorted(options)
        situation = re.sub(r"^Возвращать\s+\d{3}\s+", "", requirement)
        return {
            "kind": "closed",
            "text": f"Какой HTTP-статус должен вернуть сервис {situation}?",
            "options": options,
            "correct_option": correct,
            "reference_answer": f"{correct}: так требует задание ({requirement}).",
        }
    options = [
        requirement,
        f"Требование «{requirement}» необязательно для сдачи",
        "Достаточно описать требование в README без реализации",
    ]
    return {
        "kind": "closed",
        "text": f"Вопрос {number}. Какое утверждение соответствует требованиям задания?",
        "options": options,
        "correct_option": requirement,
        "reference_answer": f"Верно: «{requirement}» — обязательное требование задания.",
    }
