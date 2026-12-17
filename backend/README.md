# SkillProof backend

FastAPI + PostgreSQL + Redis (Taskiq, pub/sub) + MinIO. Требования и контракт: `docs/backend/prd.md`, схема API: `docs/api/openapi.json`.

## Запуск в Docker

Из корня репозитория:

```bash
docker compose up -d postgres redis minio minio-init migrate api worker scheduler
curl localhost:8000/api/health
```

| Что | Где |
|---|---|
| API и Swagger | http://localhost:8000/api, http://localhost:8000/api/docs |
| WebSocket | ws://localhost:8000/api/ws |
| PostgreSQL | localhost:55432, `skillproof` / `skillproof` |
| Redis | localhost:56379 |
| MinIO (S3 / консоль) | http://localhost:59000 / http://localhost:59001, `skillproof` / `skillproof-secret` |

Тестовые данные задаёт один файл — `organizer-kit/seed.yaml`. Его засевает сервис `seed` при каждом `docker compose up -d`, вручную — `skillproof organizer --kit ../organizer-kit`. Учётные записи: `teacher`, `teacher2`, `student1`, `student2`, пароль совпадает с логином.

## Агенты

`AGENT_CLIENT=fake` (по умолчанию) — детерминированный `FakeAgentClient`, все экраны работают без агентного сервиса. Для настоящего сервиса: `AGENT_CLIENT=http`, `AGENTS_URL` (в compose `http://agents:8100`), `AGENTS_SERVICE_TOKEN`. На стенде и при запуске вне Docker они заданы в корневом `settings.yaml` (секции `dev.backend` и `local.backend`).

## Песочницы

`LocalDockerSandboxProvider` запускает контейнер `docker:27-dind` на Docker хоста (сокет смонтирован в `api` и `worker`). Студенческий `docker compose` выполняется внутри него. Dev-стенд выполняет чужой код: сдавайте только свои и тестовые репозитории.

## Локальная разработка

```bash
cd backend                      # настройки — секция local.backend корневого settings.yaml
uv sync
docker compose -f ../docker-compose.yml up -d postgres redis minio minio-init
uv run alembic upgrade head
uv run skillproof organizer --kit ../organizer-kit
uv run uvicorn skillproof.main:app --reload --port 8000
uv run taskiq worker skillproof.worker:broker          # отдельный терминал
uv run taskiq scheduler skillproof.worker:scheduler    # отдельный терминал
```

## CLI

```bash
uv run skillproof organizer --kit ../organizer-kit   # тестовые данные стенда
uv run skillproof import --file seed.yaml     # структура и пользователи из своего файла; синоним: skillproof seed
uv run skillproof set-password --login teacher
uv run skillproof deactivate-user --login student2
uv run skillproof openapi                     # → docs/api/openapi.json
```

## Проверки

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy                     # src и tests, strict
uv run pytest                   # unit, contract, api (api — на PostgreSQL из compose, иначе пропускаются)
uv run pytest -m docker         # LocalDockerSandboxProvider на Docker хоста
```

После изменения `/api` перегенерируйте схему: `uv run skillproof openapi` (контрактный тест сверяет файл).
