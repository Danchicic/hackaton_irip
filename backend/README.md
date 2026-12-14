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

Демо-данные по макету (синтетические):

```bash
docker compose run --rm --no-deps api skillproof import --file seed.example.yaml
docker compose run --rm --no-deps api skillproof demo
```

Обе команды идемпотентны. `import` пишет сгенерированные пароли остальных студентов в `seed.example.passwords.csv` рядом с файлом (внутри контейнера; при локальном запуске — в `backend/`, файл в `.gitignore`).

| Логин | Пароль | Кто |
|---|---|---|
| `teacher` | `teacher123` | Анна Сергеевна: Веб-разработка (ИКБО-01-23, ИКБО-02-23, ИКБО-04-24), Базы данных (УЭБО-01-23) |
| `student` | `student123` | Дмитрий Алексеев, ИКБО-01-23 |
| `student2` | `student123` | второй студент ИКБО-01-23: Лабораторная №3 упала на развёртывании (`KeyError: 'DATABASE_URL'`) |
| `teacher_db`, `teacher_os` | `teacher123` | преподаватели «Баз данных» и «Операционных систем» у ИКБО-01-23 |

`skillproof demo` создаёт работы со статусами «Идёт приём», «На проверке», «Проверено» в форматах GitHub и файл, сдачи, результаты проверки, индивидуальные вопросы, замечания и оценки (экраны 1, 6, 7, С1–С5а). Практическая №2 по «Базам данных» у `student` не сдана — на ней показывается сдача файлом.

## Агенты

`AGENT_CLIENT=fake` (по умолчанию) — детерминированный `FakeAgentClient`, все экраны работают без агентного сервиса. Для настоящего сервиса: `AGENT_CLIENT=http`, `AGENTS_URL` (в compose `http://agents:8100`), `AGENTS_SERVICE_TOKEN`. Можно задать в `backend/.env` или окружении перед `docker compose up`.

## Песочницы

`LocalDockerSandboxProvider` запускает контейнер `docker:27-dind` на Docker хоста (сокет смонтирован в `api` и `worker`). Студенческий `docker compose` выполняется внутри него. Dev-стенд выполняет чужой код: сдавайте только свои и тестовые репозитории.

## Локальная разработка

```bash
cd backend
cp .env.example .env
uv sync
docker compose -f ../docker-compose.yml up -d postgres redis minio minio-init
uv run alembic upgrade head
uv run skillproof import --file seed.example.yaml && uv run skillproof demo
uv run uvicorn skillproof.main:app --reload --port 8000
uv run taskiq worker skillproof.worker:broker          # отдельный терминал
uv run taskiq scheduler skillproof.worker:scheduler    # отдельный терминал
```

## CLI

```bash
uv run skillproof import --file seed.yaml     # синоним: skillproof seed seed.yaml
uv run skillproof demo
uv run skillproof set-password --login teacher
uv run skillproof deactivate-user --login ikbo0123-05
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
