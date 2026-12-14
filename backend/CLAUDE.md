# Backend SkillProof

Инструкции для Claude Code при разработке backend (FastAPI). Общие правила репозитория — `.claude/CLAUDE.md`.

## Контекст

Пути от корня репозитория. Документы не читай целиком: ищи раздел через `rg`, читай диапазон строк.

- `docs/backend/prd.md` — главный документ: слои (3), модель данных (4), API по экранам (5), WebSocket (6), песочницы и шлюз (7), интеграция с агентами (8), CLI (9), логирование (10), план этапов (13), открытые вопросы (14).
- `docs/agents/prd.md`, раздел 8 — контракт агентного сервиса. При расхождении прав агентный сервис: бэкенд подстраивается под него.
- `docs/design/README.md` — экраны, которые обслуживает API, и отличия реализации от макета. Каждое поле ответа должно быть нужно какому-то экрану.
- `docs/architecture.md` — compose, Nginx, аутентификация, сквозные решения.

## Код

- Python 3.14, uv; FastAPI, Pydantic v2, SQLAlchemy 2 async + asyncpg, Alembic, Taskiq + Redis, MinIO (aioboto3), httpx, dishka, structlog. Пакет — `src/skillproof/`.
- Слои: `domain` ← `application` ← `infrastructure` / `presentation`. Корень композиции — `ioc.py`, `main.py`, `worker.py`; только он знает все слои.
  - `domain`: dataclass-сущности и правила, без SQLAlchemy, FastAPI, Pydantic и I/O.
  - `application`: сценарии и DTO; **все** ABC в `application/interfaces/` (`abc.ABC` + `@abstractmethod`, без `typing.Protocol`). Оркестрация пайплайна — здесь.
  - `infrastructure`: реализации ABC, включая брокер Taskiq. Не импортирует presentation.
  - `presentation`: роутеры, схемы, WS, функции задач, CLI. Бизнес-правил и SQL нет, инфраструктура — только через DI.
- Запись — сценарий + репозитории + Unit of Work, одна транзакция на сценарий, задачи ставятся после коммита. Чтение для экранов — read-сервисы `*Queries`, SQL с агрегатами, без N+1.
- Ответы для студента — отдельные DTO. Эталонные ответы, отчёт, сводка, скрытые вопросы и замечания туда не попадают даже как `null`.
- Ошибки — доменные исключения → Problem Details с машинным `code`.
- Логи только через `structlog.get_logger()`, события `snake_case` в прошедшем времени. Не логируются пароли, токены, содержимое файлов и код студентов.

## Контракт

- Меняешь `/api` — в том же изменении обнови `docs/backend/prd.md` и перегенерируй `docs/api/openapi.json` (`uv run skillproof openapi`). Контрактный тест сверяет схему.
- Меняешь обмен с агентами или шлюз песочниц — правь `docs/backend/prd.md` и `docs/agents/prd.md` вместе.
- Новое событие WS — добавь в таблицу раздела 6.

## Проверка

Команды появятся на этапе 0; ниже целевой набор, сверяйся с `pyproject.toml`.

```
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run pytest -m "not docker"          # unit, api, ws, contract
uv run pytest -m docker                # LocalDockerSandboxProvider, отдельно
```

Для разработки без агентного сервиса используй `AGENT_CLIENT=fake`. Песочницы на dev-стенде запускают чужой код: используй только свои и тестовые репозитории.
