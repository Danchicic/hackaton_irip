# SkillProof · Архитектура системы

Платформа для практических работ: преподаватель готовит задание с помощью ИИ, студент сдаёт решение ссылкой на GitHub или файлом, агенты проверяют сдачу, преподаватель проводит защиту и ставит оценку. Сценарии — `docs/use_cases.md`.

Этот документ связывает три сервиса. Детали каждого — в его PRD.

## Сервисы

```
браузер ──► nginx ──► frontend (Next.js)            страницы
              └────► backend api (FastAPI)  /api/*, /api/ws
                         │  ▲
         REST + SSE      │  │  /internal/sandboxes/* (шлюз песочниц)
                         ▼  │
                    agents (FastAPI + LangGraph)
```

| Сервис | Код | Спецификация | Отвечает за |
|---|---|---|---|
| frontend | `frontend/` | `docs/frontend/prd.md`, макет `docs/design/` | Интерфейс преподавателя и студента |
| backend | `backend/` | `docs/backend/prd.md` | Пользователи и права, задания и версии, файлы, сдачи, пайплайн и песочницы, сравнение работ, оценки, WebSocket, единственная точка входа в агентный сервис |
| agents | `agents/` | `docs/agents/*.md` (исходные), `docs/agents/prd.md` | AssignmentAgent, ReviewAgent, AssistantAgent, память преподавателя, разбор документов |

Правила связей:

- Браузер обращается только к backend через `/api`. К агентам он не обращается никогда.
- Агенты обращаются к backend только через шлюз `/internal/sandboxes/*` с токеном на одну песочницу. Наружу шлюз не публикуется.
- У каждого сервиса своя БД. Связь — по идентификаторам и версиям, внешних ключей между сервисами нет.

## Контракты

| Граница | Протокол | Где описан | Главная сторона |
|---|---|---|---|
| frontend → backend | REST `/api/*`, Problem Details, OpenAPI | `docs/backend/prd.md` 3.4, 5; `docs/api/openapi.json` | макет и `docs/frontend/prd.md` задают *что* нужно, backend — *как* |
| backend → frontend | WebSocket `/api/ws`, события-сигналы | `docs/backend/prd.md` 6 | backend |
| backend → agents | REST, SSE для чатов, `202` + опрос для проверки, `Idempotency-Key` | `docs/agents/prd.md` 8; `docs/backend/prd.md` 8 | agents |
| agents → backend | REST шлюза песочниц, JWT на песочницу | `docs/backend/prd.md` 7.3; `docs/agents/prd.md` 6 | общий, меняется в обоих документах сразу |

Контракт меняется вместе с кодом: в том же изменении правятся оба PRD (если затронута граница backend ↔ agents) и `docs/api/openapi.json` (если затронут `/api`).

## Структура репозитория

```
.claude/            CLAUDE.md (общие правила для Claude Code), skills/
docs/
  architecture.md   этот файл
  use_cases.md      пользовательские сценарии
  api/              openapi.json — генерируется из backend
  backend/prd.md
  agents/           architecture.md, *-agent.md (исходные спецификации), prd.md
  frontend/         prd.md, tasks.json
  design/           mockup.html, screens/, screenshots/, README.md (индекс и отличия от макета)
backend/            код backend; CLAUDE.md
agents/             код агентного сервиса; CLAUDE.md
frontend/           код frontend; CLAUDE.md
detector/           детекторы ИИ-генерации (CodeBERT, ModernBERT), CPU
sandbox/            образ изолированной среды local_docker (Docker-in-Docker)
organizer-kit/      данные стенда организатора (seed.yaml) и учебные файлы (files/)
docker-compose.yml  вся система; compose.dev.yaml — порты сервисов на 127.0.0.1 для разработки;
                    compose.e2e.yaml — отдельный e2e-стенд (проект skillproof-e2e, порт 8090) для Playwright и e2e/tools
settings.yaml       настройки сервисов по окружениям (dev — стенд в compose, local — запуск вне Docker)
.env.example        шаблон единственного .env: провайдер модели и ключ
```

## Запуск

Один `docker-compose.yml` в корне, поднимается командой `docker compose up -d` (корневой `README.md`): сборка, миграции, засев; команда возвращается, когда стенд готов (`nginx` стартует после `seed`).

Настройки в двух файлах в корне:

- `.env` (в git не попадает, шаблон `.env.example`) — только провайдер модели и ключ, без них compose не стартует. Других `.env` в репозитории нет.
- `settings.yaml` (в git) — всё остальное по окружениям: `dev` для стенда в compose, `local` для сервисов, запущенных через `uv run` на портах `compose.dev.yaml`. Это пароли баз и MinIO, JWT, токены между сервисами, адреса и флаги. Значения только для разработки. Сервис читает секцию `<APP_ENV>.<backend|agents|detector>`: compose задаёт `APP_ENV=dev` и монтирует файл, вне Docker по умолчанию `local`, тесты ставят `APP_ENV=test` и работают на значениях по умолчанию из кода. Приоритет: переменные окружения > `.env` > `settings.yaml` > значения по умолчанию. Контейнеры Postgres и MinIO создаются в `docker-compose.yml` с теми же паролями, что в `settings.yaml`. Образы Docker Hub тянутся через `mirror.gcr.io` и закреплены по digest. Наружу публикуется только Nginx; порты сервисов для отладки — `compose.dev.yaml` (только `127.0.0.1`).

Тестовые данные стенда задаёт только `organizer-kit/seed.yaml` (сервис `seed`, пароль учётной записи равен логину). Тесты с данными стенда не связаны: unit- и API-тесты backend и интеграционные тесты agents поднимают временные PostgreSQL и Qdrant через testcontainers, Playwright и `e2e/tools` работают на отдельном e2e-стенде `compose.e2e.yaml` (свой compose-проект `skillproof-e2e` со своими томами, порт `8090`).

| Сервис | Назначение |
|---|---|
| `nginx` | Единственный публичный порт. `/` → `frontend`, `/api/` и `/api/ws` → `api` (с `Upgrade`/`Connection` для WebSocket и без буферизации), `/internal/` не проксируется, `/kit/` — учебные файлы `organizer-kit/files`. `client_max_body_size` ≥ лимита загрузки (20 МБ) |
| `frontend` | Production-сборка Next.js (`docs/frontend/prd.md`, раздел 13) |
| `api`, `worker`, `scheduler`, `migrate` | backend (`docs/backend/prd.md`, раздел 11) |
| `postgres`, `redis`, `minio`, `minio-init` | Инфраструктура backend |
| `agents`, `agents-worker`, `agents-migrate`, `agents-postgres`, `qdrant` | Агентный сервис. Без него backend работает с `AGENT_CLIENT=fake` |
| `detector-code`, `detector-text` | Детекторы ИИ-генерации кода и русского текста на CPU. Веса скачиваются при первом старте в том `hf-cache` |
| `sandbox-image` | Только сборка образа `skillproof-sandbox:local` для песочниц `local_docker` (git, curl, зеркало `mirror.gcr.io` у вложенного dockerd) |
| `seed` | Одноразовая идемпотентная задача: учётные записи, задания и синтетические работы из `organizer-kit/seed.yaml` |

Фронтенд в режиме разработки (`next dev`) ходит в API через тот же origin: в dev Nginx проксирует `/` на `next dev`, или Next проксирует `/api` через rewrites. Origin должен быть один, иначе refresh-cookie не будет отправляться.

## Аутентификация

1. `POST /api/auth/login` → `access_token` в теле, refresh — в cookie `HttpOnly; Secure; SameSite=Strict; Path=/api/auth`.
2. Access-токен (15 минут) хранится только в памяти клиента (Zustand), не в `localStorage` и не в cookie.
3. При загрузке приложения: `POST /api/auth/refresh` → `GET /api/me` → роль → маршрут кабинета. `401` на refresh — страница входа.
4. Interceptor Axios при `401` один раз вызывает refresh и повторяет запрос. Параллельные запросы ждут один общий refresh.
5. WebSocket: первым сообщением `{"type":"auth","token":…}`, после refresh — новый `auth` без переподключения.
6. Next.js не знает токена на сервере. Защита маршрутов по роли — в клиентском layout кабинета, а не в `middleware`. Права всегда проверяет backend.

## Сквозные решения

| Тема | Решение | Где |
|---|---|---|
| Время | UTC в API, отображение в `APP_TIMEZONE` (`Europe/Moscow`, приходит в `/api/me`); дедлайн — дата, срок до 23:59:59 | `docs/backend/prd.md` 3.4 |
| Файлы | PDF, DOCX, TXT до 20 МБ; лимиты отдаёт `GET /api/files/limits`; разбор документов — только агентный сервис | `docs/backend/prd.md` 5.6 |
| Идемпотентность | `client_message_id` от фронтенда → `Idempotency-Key` к агентам | `docs/backend/prd.md` 5.3, 8 |
| Видимость студенту | Отдельные DTO; вопросы и замечания публикует преподаватель (`feedback_mode=manual`) | `docs/backend/prd.md` 5.5 |
| Отличия от макета | Единый список | `docs/design/README.md` |
| Логирование | structlog в обоих Python-сервисах, `X-Request-ID` сквозной | `docs/backend/prd.md` 10 |
