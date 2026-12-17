# SkillProof agents

Агентный сервис SkillProof (FastAPI + LangGraph). В нём три агента:

- AssignmentAgent — черновик задания;
- ReviewAgent — автопроверка;
- AssistantAgent — чат по сдаче.

К сервису обращается только backend. Контракт описан в `docs/agents/prd.md`, раздел 8.

## В составе всей системы

Сервисы `agents-postgres`, `qdrant`, `agents-migrate`, `agents`, `agents-worker` входят в корневой `docker-compose.yml`: `docker compose up -d --build` из корня репозитория поднимает их вместе с backend (`AGENT_CLIENT=http`). Ключ и модель задаются в корневом `.env`, остальные настройки — секция `dev.agents` корневого `settings.yaml`. `agents/compose.yaml` ниже — только для автономной разработки без backend; он занимает те же порты (55433, 56333, 8100), поэтому одновременно с корневым стеком его не запускайте.

## Быстрый старт без сети

```bash
cd agents
uv sync
docker compose -f compose.yaml up -d agents-postgres qdrant   # PG :55433, Qdrant :56333
uv run alembic upgrade head
SANDBOX_CLIENT=fake uv run skillproof-agents api              # http://localhost:8100
SANDBOX_CLIENT=fake uv run skillproof-agents worker           # очередь проверок
```

Весь стек в контейнерах:

```bash
docker compose -f compose.yaml up -d --build
```

В этом режиме поднимаются postgres, qdrant, migrate, `agents` на :8100 и `agents-worker`. Без backend добавьте `SANDBOX_CLIENT=fake`.

По умолчанию `LLM_PROVIDER=fake`. Это детерминированная модель: она вызывает инструменты, возвращает структурированный вывод на русском и считает хеш-эмбеддинги. Если указать `SANDBOX_CLIENT=fake`, вместо шлюза backend используется встроенное синтетическое приложение:

- `POST /register` отвечает 201, а при повторе — 409;
- в ответе утекает `password_hash`;
- `GET /users` без авторизации отвечает 401.

Значения `gateway_url` подбирают вариант приложения: если в адресе есть `clean`, приложение без утечки; если есть `unavailable`, шлюз отвечает 503.

Реальная модель — любой OpenAI-совместимый API:

```bash
LLM_PROVIDER=openai OPENAI_BASE_URL=https://.../v1 OPENAI_API_KEY=... LLM_MODEL=... EMBEDDING_MODEL=...
```

После смены модели эмбеддингов или их размерности пересоберите индекс: `uv run skillproof-agents reindex-memory`.

## Переменные окружения

Полный список со значениями по умолчанию — в `src/skillproof_agents/config.py`. Значения для стенда и запуска вне Docker — секции `dev.agents` и `local.agents` корневого `settings.yaml` (выбирается `APP_ENV`, по умолчанию `local`). Провайдер модели и ключ — в корневом `.env`, переменные окружения важнее обоих файлов. Главные:

| Переменная | Назначение |
|---|---|
| `AGENTS_SERVICE_TOKEN` | Токен backend → agents, передаётся как `Authorization: Bearer`. |
| `DATABASE_URL` | PostgreSQL сервиса: прикладные таблицы и checkpointer LangGraph. |
| `QDRANT_URL`, `QDRANT_API_KEY` | Индекс памяти преподавателя. |
| `LLM_PROVIDER` | `fake` или `openai`. |
| `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `LLM_MODEL`, `LLM_STRUCTURED_METHOD` | Параметры модели. |
| `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS` | Параметры эмбеддингов. |
| `SANDBOX_CLIENT` | `gateway` (шлюз backend `/internal/sandboxes`) или `fake`. |
| `BACKEND_URL` | `http://api:8000` в compose, `http://localhost:8000` локально. Относительный `gateway_url` разрешается от этого адреса. Если `gateway_url` указывает на другой хост, токен песочницы туда не отправляется, а инструмент получает статус «недоступен». |
| `REVIEW_RUN_TIMEOUT_S`, `CHAT_RUN_TIMEOUT_S`, `MAX_TOOL_CALLS_*`, `WORKER_*` | Лимиты запусков и параметры очереди. |

## Проверки

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy
uv run pytest tests/unit tests/integration
uv run pytest tests/evals      # реальная модель; без OPENAI_API_KEY тесты пропускаются
```

Интеграционные тесты сами поднимают PostgreSQL и Qdrant через testcontainers, для этого нужен Docker. Чтобы использовать уже запущенные сервисы, задайте `AGENTS_TEST_DATABASE_URL` и `AGENTS_TEST_QDRANT_URL`. База для тестов должна быть отдельной.

Синтетические PDF для тестов лежат в `tests/fixtures/`. Пересобрать их: `uv run python tests/fixtures/make_fixtures.py [шрифт.ttf]`.

## Ручная проверка через curl

```bash
T="Authorization: Bearer dev-agents-token"; J="content-type: application/json"
# Чат задания: создаём сессию, затем SSE-поток ответа
S=$(curl -s -X POST localhost:8100/assignment-chats -H "$T" -H "$J" \
  -d '{"teacher_id":"t-1","discipline_id":"d-1","assignment_version_ref":"v-1"}' | jq -r .session_id)
curl -N -X POST localhost:8100/assignment-chats/$S/messages -H "$T" -H "$J" -H 'Idempotency-Key: m1' \
  -d '{"text":"Добавь требование: возвращать 201 при регистрации","draft":{},"use_methodology":false,"use_memory":false}'
# Автопроверка: запуск идёт в очередь, его выполняет worker
R=$(curl -s -X POST localhost:8100/reviews -H "$T" -H "$J" -H 'Idempotency-Key: r1' -d '{
  "attempt_id":"a-1","assignment_version_id":"v-1","submission_format":"github",
  "sandbox":{"gateway_url":"/internal/sandboxes/sb-1","token":"t"},
  "requirements":[{"id":"r1","text":"Возвращать 201 при регистрации"},{"id":"r2","text":"Не возвращать хеш пароля в ответах API"}]}' | jq -r .run_id)
curl -s localhost:8100/runs/$R -H "$T" | jq '.status, .result.student'
# Документ: сервис скачивает файл по ссылке и сверяет sha256
curl -s -X POST localhost:8100/documents/inspect -H "$T" -H "$J" \
  -d '{"url":"http://<host>/otchet_lab3.pdf","sha256":"<sha256>","content_type":"application/pdf"}'
```

## Устройство

Слои:

- `domain/`
- `application/`: интерфейсы-ABC, графы, инструменты, сервисы;
- `infrastructure/`: SQLAlchemy, Qdrant, LLM, шлюз песочниц, документы;
- `presentation/`: API, worker, CLI.

Миграции лежат в `migrations/`. Таблицы checkpointer создаёт ревизия `0002`.

Чаты выполняются в процессе API, события идут в SSE. Если API перезапустится во время чата, незавершённый запуск помечается `failed`.

Проверки (`review`, `individual_questions`) выполняет worker из очереди PostgreSQL: `FOR UPDATE SKIP LOCKED` с арендой. При восстановлении запуск сверяет журнал вызовов: незавершённые чтения становятся `failed`, незавершённые записи — `unknown`. Записи автоматически не повторяются, и требование остаётся без подтверждения.
