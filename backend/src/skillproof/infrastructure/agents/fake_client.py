"""FakeAgentClient (``AGENT_CLIENT=fake``): deterministic emulation of the agent service.

State (chats, runs, memory) lives in Redis so the API process and the worker see the same data.
Answers are canned and depend only on the input, so every screen can be shown without an LLM.
"""

import asyncio
import hashlib
import io
import json
import re
import time
import uuid
import zipfile
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
from redis.asyncio import Redis

from skillproof.application.dto.agents import (
    AgentChatMessage,
    AgentEvent,
    AgentRunState,
    AssignmentChatInput,
    DocumentInspection,
    FileLink,
    MemoryRuleData,
    PreferenceData,
    ProfileUpdateInput,
    QuestionsGenerateInput,
    ReviewInput,
    SubmissionChatInput,
)
from skillproof.application.interfaces.agents import AgentClient, AgentSessionNotFoundError
from skillproof.config import Settings
from skillproof.domain.common.errors import NotFoundError
from skillproof.domain.reviews.entities import RunStatus
from skillproof.infrastructure.agents import common

PREFIX = "skillproof:fake-agent"
TTL_S = 30 * 24 * 3600

DEFAULT_REQUIREMENTS = [
    ("Реализованы CRUD-эндпоинты для основной сущности", "Проверить маршруты и коды ответов"),
    ("Данные сохраняются в базе данных, схема создаётся миграциями", "Проверить миграции и подключение к БД"),
    ("Приложение запускается командой docker compose up", "Собрать и поднять проект на ВМ"),
]
OPEN_QUESTIONS = [
    ("Почему вы выбрали такую структуру проекта?", "Слои отделены, зависимости направлены внутрь."),
    ("Как обрабатываются ошибки валидации входных данных?", "Через схемы и единый формат ошибок."),
    ("Что произойдёт при повторной отправке того же запроса?", "Объяснение идемпотентности операции."),
    ("Как вы проверяли работу приложения?", "Тесты и ручная проверка основных сценариев."),
]
CLOSED_QUESTIONS = [
    ("Какой код ответа вернёт успешное создание ресурса?", ["200", "201", "204", "400"], "201"),
    ("Какой метод HTTP идемпотентен?", ["POST", "PUT", "PATCH", "CONNECT"], "PUT"),
    (
        "Где хранить секреты приложения?",
        ["В коде", "В переменных окружения", "В README", "В логах"],
        "В переменных окружения",
    ),
]
CHAT_REPLIES: list[tuple[tuple[str, ...], str, list[dict[str, Any]]]] = [
    (
        ("тест", "pytest", "покрыт"),
        "Запустил pytest на ВМ: 14 тестов, 14 прошли, покрытие 58%. "
        "Тесты не покрывают обработку ошибок в notes/service.py.",
        [{"kind": "test", "ref": "pytest -q", "excerpt": "14 passed in 2.31s; TOTAL coverage 58%"}],
    ),
    (
        ("сценари",),
        "Предлагаю сценарий проверки: создать заметку, получить её по id, удалить и убедиться, что повторный запрос "
        "возвращает 404.",
        [{"kind": "http", "ref": "POST /notes", "excerpt": "201 Created"}],
    ),
    (
        ("лог", "ошиб", "упал"),
        "Посмотрел логи контейнера api: ошибок при запуске нет, приложение слушает порт 8000.",
        [{"kind": "log", "ref": "docker compose logs api", "excerpt": "Uvicorn running on http://0.0.0.0:8000"}],
    ),
]
DEFAULT_CHAT_REPLY: tuple[str, list[dict[str, Any]]] = (
    "Проверил репозиторий на ВМ: сервис отвечает на /health, структура проекта соответствует заданию.",
    [{"kind": "http", "ref": "GET /health", "excerpt": "200 OK"}],
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _seed(*parts: object) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def _chunks(text: str, size: int = 24) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)] or [""]


class FakeAgentClient(AgentClient):
    def __init__(self, redis: Redis, settings: Settings, http: httpx.AsyncClient) -> None:
        self._redis = redis
        self._delay = settings.fake_agent_delay_s
        self._review_s = settings.fake_review_duration_s
        self._http = http

    # --- storage helpers ---------------------------------------------------------------------

    async def _get(self, key: str) -> dict[str, Any] | None:
        raw = await self._redis.get(f"{PREFIX}:{key}")
        return json.loads(raw) if raw else None

    async def _set(self, key: str, value: dict[str, Any]) -> None:
        await self._redis.set(f"{PREFIX}:{key}", json.dumps(value, ensure_ascii=False, default=str), ex=TTL_S)

    async def _append(self, session_id: str, message: dict[str, Any]) -> None:
        key = f"{PREFIX}:chat:{session_id}:messages"
        await self._redis.rpush(key, json.dumps(message, ensure_ascii=False, default=str))
        await self._redis.expire(key, TTL_S)

    async def _require_session(self, session_id: str) -> None:
        if await self._get(f"session:{session_id}") is None:
            raise AgentSessionNotFoundError

    async def _messages(self, session_id: str) -> list[AgentChatMessage]:
        await self._require_session(session_id)
        raw = await self._redis.lrange(f"{PREFIX}:chat:{session_id}:messages", 0, -1)
        return [common.chat_message(json.loads(item)) for item in raw]

    async def _pause(self) -> None:
        if self._delay > 0:
            await asyncio.sleep(self._delay)

    async def _stream_reply(
        self,
        session_id: str,
        user_role: str,
        user_text: str,
        reply: str,
        steps: list[dict[str, Any]],
        evidence: list[dict[str, Any]],
        draft: dict[str, Any] | None,
        idempotency_key: str,
    ) -> AsyncIterator[AgentEvent]:
        await self._require_session(session_id)
        existing = await self._get(f"idem:{idempotency_key}")
        run_id = existing["run_id"] if existing else str(uuid.uuid4())
        if existing is None:
            await self._set(f"idem:{idempotency_key}", {"run_id": run_id})
            await self._append(
                session_id,
                {"id": str(uuid.uuid4()), "role": user_role, "text": user_text, "created_at": _now(), "run_id": run_id},
            )
        yield AgentEvent("run_started", {"run_id": run_id})
        for step in steps:
            await self._pause()
            yield AgentEvent("step", {"run_id": run_id, **step, "status": "started"})
            yield AgentEvent("step", {"run_id": run_id, **step, "status": "finished"})
        for chunk in _chunks(reply):
            await asyncio.sleep(self._delay / 6)
            yield AgentEvent("message_delta", {"run_id": run_id, "text": chunk})
        if draft is not None:
            yield AgentEvent("draft", {"run_id": run_id, **draft})
        message_id = str(uuid.uuid4())
        full_evidence = [{"id": f"ev-{i + 1}", "run_id": run_id, **e} for i, e in enumerate(evidence)]
        if existing is None:
            await self._append(
                session_id,
                {
                    "id": message_id,
                    "role": "assistant",
                    "text": reply,
                    "created_at": _now(),
                    "run_id": run_id,
                    "run_status": "completed",
                    "steps": [{**s, "status": "finished"} for s in steps],
                    "evidence": full_evidence,
                    "draft": draft,
                },
            )
            await self._set(
                f"run:{run_id}", {"run_id": run_id, "status": "completed", "result": {"message_id": message_id}}
            )
        yield AgentEvent(
            "message_completed", {"run_id": run_id, "message_id": message_id, "text": reply, "evidence": full_evidence}
        )
        yield AgentEvent("run_finished", {"run_id": run_id, "status": "completed", "partial_reason": None})

    # --- assignment chat ---------------------------------------------------------------------

    async def create_assignment_chat(
        self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, assignment_version_id: uuid.UUID
    ) -> str:
        session_id = str(uuid.uuid4())
        await self._set(f"session:{session_id}", {"teacher_id": str(teacher_id), "discipline_id": str(discipline_id)})
        return session_id

    def stream_assignment_message(
        self, session_id: str, payload: AssignmentChatInput, idempotency_key: str
    ) -> AsyncIterator[AgentEvent]:
        existing = payload.draft.requirements
        sources: list[dict[str, Any]] = [{"kind": "chat", "label": "Чат с ассистентом", "ref": None}]
        if payload.methodology is not None and payload.use_methodology:
            sources.insert(0, {"kind": "methodology", "label": payload.methodology.original_name, "ref": "p. 1"})
        if existing:
            ops = [
                {
                    "op": "add",
                    "requirement": {
                        "text": f"Учтено уточнение преподавателя: {payload.text.strip()[:200]}",
                        "check_hint": "Проверить по описанию преподавателя",
                        "sources": sources[-1:],
                    },
                }
            ]
            reply = "Добавил требование по вашему уточнению. Остальные пункты черновика не менял."
        else:
            ops = [
                {"op": "add", "requirement": {"text": text, "check_hint": hint, "sources": sources}}
                for text, hint in DEFAULT_REQUIREMENTS
            ]
            reply = (
                "Составил черновик из трёх требований по описанию задания"
                + (" и методичке." if len(sources) > 1 else ".")
                + " Проверьте формулировки и добавьте недостающее."
            )
        steps = [{"node": "plan", "tool": None, "summary": "Разбор описания задания"}]
        if len(sources) > 1:
            steps.append({"node": "methodology", "tool": "read_document", "summary": "Чтение методички"})
        steps.append({"node": "draft", "tool": None, "summary": "Формирование требований"})
        draft = {"kind": "assignment", "requirement_ops": ops, "questions": [], "conflicts": []}
        return self._stream_reply(session_id, "teacher", payload.text, reply, steps, [], draft, idempotency_key)

    def stream_assignment_questions(
        self, session_id: str, payload: QuestionsGenerateInput, idempotency_key: str
    ) -> AsyncIterator[AgentEvent]:
        taken = {str(q.get("text")) for q in payload.draft.questions}
        questions: list[dict[str, Any]] = []
        if payload.kind == "closed":
            for text, options, correct in CLOSED_QUESTIONS:
                if text not in taken and len(questions) < payload.count:
                    questions.append({"kind": "closed", "text": text, "options": options, "correct_option": correct})
        else:
            for text, answer in OPEN_QUESTIONS:
                if text not in taken and len(questions) < payload.count:
                    questions.append({"kind": "open", "text": text, "reference_answer": answer})
        label = "закрытых" if payload.kind == "closed" else "открытых"
        reply = f"Подготовил {len(questions)} {label} вопроса по требованиям черновика."
        steps = [{"node": "questions", "tool": None, "summary": "Генерация вопросов"}]
        draft = {"kind": "assignment", "requirement_ops": [], "questions": questions, "conflicts": []}
        return self._stream_reply(
            session_id, "teacher", f"Сгенерировать {label} вопросы", reply, steps, [], draft, idempotency_key
        )

    async def assignment_chat_messages(self, session_id: str) -> list[AgentChatMessage]:
        return await self._messages(session_id)

    # --- reviews -----------------------------------------------------------------------------

    async def start_review(self, payload: ReviewInput, idempotency_key: str) -> str:
        existing = await self._get(f"idem:{idempotency_key}")
        if existing:
            return str(existing["run_id"])
        run_id = str(uuid.uuid4())
        await self._set(f"idem:{idempotency_key}", {"run_id": run_id})
        await self._set(
            f"run:{run_id}",
            {
                "run_id": run_id,
                "kind": "review",
                "ready_at": time.time() + self._review_s,
                "result": self._review_result(payload),
            },
        )
        return run_id

    def _review_result(self, payload: ReviewInput) -> dict[str, Any]:
        requirements = []
        feedback = []
        evidence = []
        passed = 0
        for index, req in enumerate(payload.requirements):
            text = str(req.get("text") or "")
            failed = bool(re.search(r"покрыт|coverage", text, re.I)) or (
                _seed(payload.attempt_id, req.get("id")) % 9 == 0 and index > 0
            )
            ev_id = f"ev-{index + 1}"
            evidence.append(
                {
                    "id": ev_id,
                    "kind": "test" if failed else ("file" if payload.document else "http"),
                    "ref": "pytest --cov"
                    if failed
                    else (payload.document.original_name if payload.document else "GET /health"),
                    "excerpt": "TOTAL coverage 58%" if failed else "Проверка пройдена",
                }
            )
            if failed:
                requirements.append(
                    {
                        "requirement_id": req.get("id"),
                        "status": "failed",
                        "explanation": (
                            "Требование выполнено не полностью: найденные доказательства не подтверждают его."
                        ),
                        "evidence_ids": [ev_id],
                    }
                )
                feedback.append(
                    {
                        "requirement_id": req.get("id"),
                        "text": "Требование выполнено не полностью. Перечитайте формулировку и доработайте этот пункт.",
                    }
                )
            else:
                passed += 1
                requirements.append(
                    {
                        "requirement_id": req.get("id"),
                        "status": "passed",
                        "explanation": "Требование выполнено, подтверждено проверкой.",
                        "evidence_ids": [ev_id],
                    }
                )
        total = len(payload.requirements)
        return {
            "teacher": {
                "requirements": requirements,
                "evidence": evidence,
                "summary": f"Выполнено {passed} из {total} требований. Работа запускается, основные сценарии работают.",
                "individual_questions": self._individual_questions(payload.attempt_id, 0),
                "requirements_passed": passed,
                "requirements_total": total,
                "partial_reason": None,
            },
            "student": {"feedback": feedback},
        }

    @staticmethod
    def _individual_questions(attempt_id: object, offset: int) -> list[dict[str, Any]]:
        pool = [
            (
                "Покажите, где в коде обрабатывается запрос на удаление, и объясните порядок действий.",
                "Код обработчика",
            ),
            ("Почему тесты покрывают не весь код сервиса? Какие случаи остались без проверки?", "Отчёт о покрытии"),
            ("Как приложение получает строку подключения к базе данных?", "Конфигурация приложения"),
            ("Что изменится, если два клиента одновременно обновят одну запись?", "Логика обновления"),
            ("Зачем в проекте нужен отдельный слой сервисов?", "Структура проекта"),
        ]
        start = (_seed(attempt_id) + offset) % len(pool)
        return [
            {
                "text": pool[(start + i) % len(pool)][0],
                "basis": pool[(start + i) % len(pool)][1],
                "reference_answer": "Ожидается объяснение со ссылкой на конкретный код.",
            }
            for i in range(3)
        ]

    async def generate_individual_questions(self, review_run_id: str, idempotency_key: str) -> str:
        existing = await self._get(f"idem:{idempotency_key}")
        if existing:
            return str(existing["run_id"])
        run_id = str(uuid.uuid4())
        await self._set(f"idem:{idempotency_key}", {"run_id": run_id})
        await self._set(
            f"run:{run_id}",
            {
                "run_id": run_id,
                "kind": "individual_questions",
                "ready_at": time.time() + 2,
                "result": {"teacher": {"individual_questions": self._individual_questions(review_run_id, 2)}},
            },
        )
        return run_id

    async def get_run(self, run_id: str) -> AgentRunState:
        run = await self._get(f"run:{run_id}")
        if run is None:
            raise NotFoundError("agents.not_found", "Запуск не найден")
        if float(run.get("ready_at", 0)) > time.time():
            return AgentRunState(run_id=run_id, status=RunStatus.RUNNING)
        return AgentRunState(run_id=run_id, status=RunStatus(run.get("status", "completed")), result=run.get("result"))

    # --- submission chat ---------------------------------------------------------------------

    async def create_submission_chat(self, attempt_id: uuid.UUID, review_run_id: str | None) -> str:
        session_id = str(uuid.uuid4())
        await self._set(f"session:{session_id}", {"attempt_id": str(attempt_id)})
        return session_id

    def stream_submission_message(
        self, session_id: str, payload: SubmissionChatInput, idempotency_key: str
    ) -> AsyncIterator[AgentEvent]:
        lowered = payload.text.lower()
        reply, evidence = DEFAULT_CHAT_REPLY
        for keys, text, ev in CHAT_REPLIES:
            if any(k in lowered for k in keys):
                reply, evidence = text, ev
                break
        if payload.document is not None and payload.sandbox is None:
            reply = f"Прочитал документ {payload.document.original_name}: структура соответствует заданию."
            evidence = [{"kind": "page", "ref": "p. 1", "excerpt": payload.document.original_name}]
        draft = None
        if "сценари" in lowered:
            draft = {
                "kind": "scenario",
                "scenario": {
                    "title": "Создание и удаление заметки",
                    "conditions": "Сервис запущен, база пустая",
                    "steps": ["POST /notes с заголовком", "GET /notes/{id}", "DELETE /notes/{id}", "GET /notes/{id}"],
                    "expected": "Последний запрос возвращает 404",
                    "evidence_ids": ["ev-1"],
                },
            }
        steps: list[dict[str, Any]] = [
            {"node": "tools", "tool": "exec" if payload.sandbox else "read_document", "summary": "Сбор фактов"},
            {"node": "answer", "tool": None, "summary": "Формирование ответа"},
        ]
        return self._stream_reply(session_id, "teacher", payload.text, reply, steps, evidence, draft, idempotency_key)

    async def submission_chat_messages(self, session_id: str) -> list[AgentChatMessage]:
        return await self._messages(session_id)

    # --- memory ------------------------------------------------------------------------------

    def _memory_key(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> str:
        return f"{PREFIX}:memory:{teacher_id}:{discipline_id}"

    async def list_memory_rules(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> list[MemoryRuleData]:
        raw = await self._redis.hgetall(self._memory_key(teacher_id, discipline_id))
        rules = [common.memory_rule(json.loads(v)) for v in raw.values()]
        return sorted(rules, key=lambda r: r.id)

    async def create_memory_rule(
        self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, text: str, source_ref: str | None
    ) -> MemoryRuleData:
        if source_ref:
            for rule in await self.list_memory_rules(teacher_id, discipline_id):
                if rule.source_ref == source_ref:
                    return rule
        raw: dict[str, Any] = {
            "id": str(uuid.uuid7()),
            "teacher_id": str(teacher_id),
            "discipline_id": str(discipline_id),
            "text": text,
            "source_ref": source_ref,
        }
        await self._redis.hset(
            self._memory_key(teacher_id, discipline_id), raw["id"], json.dumps(raw, ensure_ascii=False)
        )
        return common.memory_rule(raw)

    async def update_memory_rule(
        self, rule_id: str, teacher_id: uuid.UUID, discipline_id: uuid.UUID, text: str
    ) -> MemoryRuleData:
        key = self._memory_key(teacher_id, discipline_id)
        raw = await self._redis.hget(key, rule_id)
        if raw is None:
            raise NotFoundError("memory.rule.not_found", "Правило не найдено")
        rule = json.loads(raw) | {"text": text}
        await self._redis.hset(key, rule_id, json.dumps(rule, ensure_ascii=False))
        return common.memory_rule(rule)

    async def delete_memory_rule(self, rule_id: str, teacher_id: uuid.UUID, discipline_id: uuid.UUID) -> None:
        removed = await self._redis.hdel(self._memory_key(teacher_id, discipline_id), rule_id)
        if not removed:
            raise NotFoundError("memory.rule.not_found", "Правило не найдено")

    # --- profile -----------------------------------------------------------------------------
    # The fake service learns nothing: preferences appear only in the real agent service.

    def _profile_key(self, teacher_id: uuid.UUID) -> str:
        return f"{PREFIX}:profile:{teacher_id}"

    async def start_profile_update(self, payload: ProfileUpdateInput, idempotency_key: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, idempotency_key))

    async def list_preferences(self, teacher_id: uuid.UUID, discipline_ids: list[uuid.UUID]) -> list[PreferenceData]:
        raw = await self._redis.hgetall(self._profile_key(teacher_id))
        allowed = {str(d) for d in discipline_ids}
        items = [common.preference(json.loads(v)) for v in raw.values()]
        return [
            p for p in items if p.state != "deleted" and (p.scope == "general" or (p.discipline_id or "") in allowed)
        ]

    async def update_preference(
        self, teacher_id: uuid.UUID, preference_id: str, changes: dict[str, str]
    ) -> PreferenceData:
        key = self._profile_key(teacher_id)
        raw = await self._redis.hget(key, preference_id)
        if raw is None:
            raise NotFoundError("agents.not_found", "Объект в сервисе агентов не найден")
        data = json.loads(raw) | changes
        data["edited_by_teacher"] = True
        data["version"] = int(data.get("version") or 1) + 1
        await self._redis.hset(key, preference_id, json.dumps(data, ensure_ascii=False))
        return common.preference(data)

    async def delete_preference(self, teacher_id: uuid.UUID, preference_id: str) -> None:
        if not await self._redis.hdel(self._profile_key(teacher_id), preference_id):
            raise NotFoundError("agents.not_found", "Объект в сервисе агентов не найден")

    # --- documents ---------------------------------------------------------------------------

    async def inspect_document(self, document: FileLink) -> DocumentInspection:
        response = await self._http.get(document.url, timeout=10)
        response.raise_for_status()
        return inspect_bytes(response.content, document.content_type)


def inspect_bytes(data: bytes, content_type: str) -> DocumentInspection:
    """Crude text extraction good enough for page counts and similarity in development."""
    if content_type == "application/pdf" or data.startswith(b"%PDF"):
        pages = len(re.findall(rb"/Type\s*/Page(?!s)", data)) or None
        strings = re.findall(rb"\(([^()\\]{2,})\)\s*Tj", data)
        text = " ".join(s.decode("latin-1", errors="ignore") for s in strings)
        return DocumentInspection(page_count=pages, text=text[:200_000], text_truncated=len(text) > 200_000)
    if data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
        except KeyError, zipfile.BadZipFile:
            return DocumentInspection(page_count=None, text="")
        text = re.sub(r"<[^>]+>", " ", xml.replace("</w:p>", "\n"))
        text = re.sub(r"[ \t]+", " ", text)
        return DocumentInspection(
            page_count=max(1, len(text.split()) // 300 + 1), text=text[:200_000], text_truncated=len(text) > 200_000
        )
    text = data.decode("utf-8", errors="ignore")
    return DocumentInspection(
        page_count=max(1, len(text.splitlines()) // 50 + 1), text=text[:200_000], text_truncated=len(text) > 200_000
    )
