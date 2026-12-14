# SkillProof

Платформа практических работ: преподаватель готовит задание с ИИ, студент сдаёт решение (GitHub или файл), агенты проверяют сдачу, преподаватель проводит защиту и ставит оценку. Три сервиса в одном репозитории: `frontend/` (Next.js), `backend/` (FastAPI), `agents/` (FastAPI + LangGraph). Схема системы — `docs/architecture.md`.

В каждой папке сервиса есть свой `CLAUDE.md`. Он загружается, когда работаешь с файлами этой папки, и содержит правила сервиса. Этот файл — только общие правила.

## Где что лежит

| Нужно | Читай |
|---|---|
| Как связаны сервисы, контракты, compose, аутентификация | `docs/architecture.md` |
| Сценарии пользователей | `docs/use_cases.md` |
| API backend (эндпоинты, WS, модель данных) | `docs/backend/prd.md` |
| Поведение агентов | `docs/agents/architecture.md`, `docs/agents/*-agent.md`, затем `docs/agents/prd.md` |
| Требования к фронтенду и задачи | `docs/frontend/prd.md`, `docs/frontend/tasks.json` |
| Макет | `docs/design/README.md` (индекс экранов, отличия от макета) → `docs/design/screenshots/*.png`, `docs/design/screens/*.html` |
| OpenAPI | `docs/api/openapi.json` (генерируется backend) |

Документы большие. Не читай их целиком и не подключай через `@`: ищи нужный раздел через `rg` и читай диапазон строк.

`docs/design/mockup.html` весит 8 МБ, это бандл. Никогда не читай его как текст: пользуйся `screens/` и `screenshots/`.

## Приоритет источников

1. Поведение ИИ и данные агентов — `docs/agents/*-agent.md` и `docs/agents/architecture.md`; ниже них `docs/agents/prd.md`.
2. Что видит и делает пользователь — макет (`docs/design/`) с учётом списка отличий в `docs/design/README.md`, затем `docs/frontend/prd.md` и `docs/use_cases.md`.
3. `docs/backend/prd.md` подстраивается под оба пункта. Расхождение не решается молча в коде: его записывают в раздел «Открытые вопросы» нужного PRD.

## Общие правила

- Документация на русском, код, идентификаторы и коммиты — на английском.
- Границы сервисов: браузер → только `/api` backend; backend → агенты по REST/SSE; агенты → backend только через шлюз `/internal/sandboxes`. Прямых обращений в обход нет.
- Контракт меняется вместе с кодом и в одном изменении: граница backend ↔ agents — оба PRD; `/api` — `docs/backend/prd.md` и `docs/api/openapi.json`; отличие UI от макета — `docs/design/README.md`.
- Не выдумывай эндпоинты, DTO, статусы и события: бери их из PRD или OpenAPI. Если контракта нет, это блокер, его нужно записать.
- Эталонные ответы, отчёт и сводка преподавателя, скрытые вопросы и замечания никогда не попадают в ответы для студента.
- Для демо и тестов используй только синтетические данные; секреты не коммить (`.env` в `.gitignore`, в репозитории только `.env.example`).
- Git: коммитить и пушить только по просьбе пользователя.

## Скиллы

- `skillproof-agents` — агентный сервис (графы, LLM, инструменты ВМ, память).
- Для фронтенда: `feature-sliced-design`, `shadcn`, `tailwindcss`, `tanstack-query`, `zustand`, `form-builder`, `zod-4`, `axios`, `react-testing`, `playwright-core`, `frontend-a11y`. Подключай только нужные под задачу.
- Библиотечные API сверяй через Context7, а не по памяти.
