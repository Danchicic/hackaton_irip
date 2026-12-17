# Каталог книг — CRUD API на FastAPI

Лабораторная работа 4. Сервис хранит книги в PostgreSQL и даёт полный набор операций CRUD, фильтры и пагинацию списка. Автотесты на pytest проверяют запущенный сервис по HTTP.

Стек: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, PostgreSQL 16, pytest, httpx, Docker Compose.

## Запуск сервиса

```bash
docker compose up -d --build
curl http://localhost:8000/health   # {"status":"ok"}
```

Compose поднимает два сервиса: `db` (PostgreSQL) и `api` (порт 8000). `api` стартует после того, как `db` прошла healthcheck, и при старте сам создаёт таблицу `books`. Подключение к базе передаётся через переменную окружения `DATABASE_URL`; логин и пароль в `docker-compose.yml` учебные.

Если порт 8000 на машине занят, опубликуйте сервис на другом порту: `API_PORT=8080 docker compose up -d --build`.

Документация OpenAPI: http://localhost:8000/docs.

## Запуск тестов

В контейнере, против сервиса `api` из compose:

```bash
docker compose --profile test run --rm tests
```

Локально, против уже запущенного сервиса:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
BASE_URL=http://localhost:8000 pytest
```

Тестовые данные лежат в `tests/data/books.json` (книги и авторы выдуманы). Фикстуры создают книги через API, подменяют последние 7 цифр ISBN на уникальные для запуска и удаляют всё созданное после каждого теста, поэтому тесты можно запускать повторно на той же базе.

## Остановка

```bash
docker compose down        # остановить сервисы
docker compose down -v     # остановить и удалить данные базы
```

## Эндпоинты

| Метод и путь | Назначение | Успех | Ошибки |
|---|---|---|---|
| `GET /health` | Проверка работоспособности | 200 | 503 |
| `POST /books` | Создать книгу | 201 | 409, 422 |
| `GET /books` | Список с фильтрами `author`, `available` и пагинацией `limit` (1–100, по умолчанию 20), `offset` (от 0) | 200 | 422 |
| `GET /books/{id}` | Получить книгу | 200 | 404 |
| `PUT /books/{id}` | Заменить книгу целиком | 200 | 404, 409, 422 |
| `PATCH /books/{id}` | Изменить переданные поля | 200 | 404, 409, 422 |
| `DELETE /books/{id}` | Удалить книгу | 204 | 404 |

Если база недоступна, сервис отвечает `503 {"detail": "Database unavailable"}` без текста ошибки драйвера.

## Пример запроса

```bash
curl -X POST http://localhost:8000/books \
  -H 'Content-Type: application/json' \
  -d '{"title": "Тихий берег", "author": "Анна Северова", "year": 2019, "isbn": "9785000000011", "pages": 312}'
```

Ответ `201 Created`:

```json
{"id": 1, "title": "Тихий берег", "author": "Анна Северова", "year": 2019,
 "isbn": "9785000000011", "pages": 312, "available": true,
 "created_at": "2026-12-01T12:00:00.123456Z"}
```

Список доступных книг автора, в имени которого есть «север» (без учёта регистра):

```bash
curl -G http://localhost:8000/books --data-urlencode 'author=север' -d available=true -d limit=10
```

## Структура

```
app/
  main.py      # приложение и эндпоинты
  models.py    # модель SQLAlchemy
  schemas.py   # схемы Pydantic и правила валидации
  db.py        # подключение к базе и сессия
tests/
  conftest.py      # фикстуры: HTTP-клиент, тестовые данные, создание и удаление книг
  data/books.json  # тестовые данные
  test_books.py    # тесты API
Dockerfile
docker-compose.yml
requirements.txt
```
