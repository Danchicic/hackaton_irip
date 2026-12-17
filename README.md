# SkillProof

Платформа практических работ: преподаватель готовит задание с ИИ, студент сдаёт решение (ZIP, GitHub или документ), агенты запускают и проверяют работу в изолированной среде, преподаватель проводит защиту и ставит оценку.

## Запуск одной командой

Если `.env` уже заполнен, откройте корень репозитория (каталог с `docker-compose.yml`) и выполните

```bash
docker compose up -d --build
```

Эта команда подходит для первого запуска и после обновления кода. Compose собирает каждый локальный образ один раз, запускает сервисы, применяет миграции и загружает учебные данные. Отдельная сборка образов не требуется.

Когда запустится `nginx`, откройте [SkillProof](http://localhost:8080). Для входа преподавателем используйте `teacher` / `teacher`, студентом — `student1` / `student1`.

### Что нужно заранее

| | |
|---|---|
| Docker | Docker Desktop 4.30+ (macOS, Windows с WSL 2) или Docker Engine 27+ с Compose v2.24+ (Linux). Linux-контейнеры, разрешены `--privileged` контейнеры (rootless Docker и Podman не поддерживаются) |
| Ресурсы Docker | от 6 ГБ памяти (рекомендуется 8), от 2 CPU (рекомендуется 4), ~15 ГБ свободного диска |
| Сеть | доступ к `mirror.gcr.io`, `ghcr.io`, `pypi.org`, `download.pytorch.org`, `registry.npmjs.org`, `huggingface.co` (веса детекторов), `github.com` (сдачи через GitHub) и к API провайдера модели |
| Порт | `8080` на компьютере (меняется в `HTTP_PORT`) |
| Модель | OpenAI-совместимый провайдер: модель с вызовом инструментов и структурированным ответом, модель эмбеддингов |

Если файла `.env` ещё нет, создайте его командой `cp .env.example .env`. Заполните `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `LLM_MODEL` и `EMBEDDING_MODEL`. Если пропустить обязательную переменную, Compose укажет её имя при запуске. Файл `.env` исключён из Git.

Остальные настройки стенда находятся в секции `dev` файла [`settings.yaml`](settings.yaml). Пароли и токены в этом файле публичны и предназначены только для локального запуска. Секция `local` используется при запуске сервисов вне Docker через `uv run`.

### Как проверить запуск

```bash
docker compose ps -a
```

| Что видно в списке | Что это значит |
|---|---|
| `nginx` в состоянии `Up`, у `api`, `frontend` и `agents` статус `healthy` | Можно открыть приложение и войти в учётную запись |
| `Exited (0)` у `migrate`, `agents-migrate`, `minio-init`, `seed`, `sandbox-image` и `detector-image` | Все шесть одноразовых задач успешно завершились. Перезапускать их вручную не нужно |
| `health: starting` у `detector-code` или `detector-text` | При первом запуске детекторы скачивают веса (около 640 МБ суммарно). Приложением уже можно пользоваться. Расчёт процента станет доступен после перехода соответствующего детектора в `healthy` |

## Адреса и учётные записи

| | |
|---|---|
| Компьютер | http://localhost:8080 |
| Телефон | `http://<IP компьютера>:8080` в той же Wi-Fi-сети (IP на macOS: `ipconfig getifaddr en0`, на Linux: `hostname -I`). Наружу публикуется только этот порт: базы, MinIO, API агентов и Docker недоступны из сети |
| Учебные файлы | http://localhost:8080/kit/ или папка [`organizer-kit/files`](organizer-kit/files) |

| Логин | Роль | Для чего |
|---|---|---|
| `teacher` | преподаватель, дисциплины «Разработка веб-API» и «Проектирование баз данных» | все истории, правила дисциплины, профиль |
| `teacher2` | преподаватель «Разработки веб-API» | проверка изоляции: правил и профиля `teacher` не видит |
| `student1`, `student2` | студенты группы ПИ-31 | сдачи |

Пароль совпадает с логином (`teacher` / `teacher`, `student1` / `student1`) и восстанавливается при каждом запуске. Все тестовые данные задаёт один файл — [`organizer-kit/seed.yaml`](organizer-kit/seed.yaml).

**Что уже есть после запуска.** Опубликованы задания: «ЛР 3. REST API пользователей (автопроверка)», «… (разбор в чате)», «ЛР 1. Сумма положительных чисел» с шаблоном, «Практика 2. Время отклика веб-сервиса (отчёт)» (документ) и «Практика 3. Проект на GitHub». Сданные работы, правило дисциплины, задание для историй 1 и 5, чаты, сценарии, анализы, вопросы, оценки и профиль преподавателя не создаются заранее: их делают в интерфейсе.

**Учебные файлы** (`organizer-kit/files`): методички `users_api_metodichka.pdf`, `memory_*.pdf`, `practice2_metodichka.pdf`; проекты `users-api-correct.zip`, `users-api-no-auth.zip`, `users-api-hash-leak.zip`, `users-api-dup-201.zip`; шаблон и решения `similarity-*.zip`; задание `books_api_zadanie.docx` (CRUD API на FastAPI + PostgreSQL с HTTP-тестами) и эталонное решение `books-api-crud.zip`; отчёты `report-*.pdf|docx|txt`. Пересборка: `agents/.venv/bin/python e2e/tools/build_organizer_kit.py`.

## Остановка и повторный запуск

| Действие | Команда |
|---|---|
| Остановить стенд с сохранением данных | `docker compose stop` |
| Запустить после остановки без изменений в коде | `docker compose up -d` |
| Пересобрать и запустить после обновления кода | `docker compose up -d --build` |
| Удалить контейнеры и сохранить тома с данными | `docker compose down` |
| **Удалить контейнеры, все данные стенда и кэш весов** | `docker compose down -v` |

Если сборка прервалась, устраните причину ошибки и повторите `docker compose up -d --build`. Очищать кэш и удалять тома перед повторной сборкой не нужно.

## Диагностика

| Симптом | Что делать |
|---|---|
| `required variable … is missing a value` | впишите значение в `.env`, шаблон — `.env.example` |
| `port is already allocated` | освободите порт 8080 или задайте `HTTP_PORT` в `.env` |
| `service "seed" didn't complete successfully` | Проверьте причину в `docker compose logs seed` и данные в [`organizer-kit/seed.yaml`](organizer-kit/seed.yaml) |
| `service "migrate"` / `"agents-migrate"` didn't complete successfully | `docker compose logs <сервис>`. `password authentication failed` — тома баз созданы с другими паролями, чем в `settings.yaml` (например, стендом со сгенерированными секретами): `docker compose down -v` и запуск заново |
| Ассистент и проверки не работают | проверьте модель: `docker compose exec agents skillproof-agents check-provider`. `HTTP 401` — ключ, `402` — баланс, `404` — модель. Заглушки вместо модели не подключаются |
| Песочница студенческого проекта не запускается | нужен Docker с разрешёнными `--privileged` контейнерами (не rootless, не Podman). Студенческий код на хосте не запускается. Журнал: `docker compose logs worker` |
| Ошибка сборки образов | проверьте доступ к адресам из раздела «Сеть» и повторите `docker compose up -d --build` |
| Процент ИИ-генерации — «Проверка недоступна» | `docker compose ps detector-code detector-text`; причина — `docker compose logs detector-code` (или `detector-text`). Если упёрлись в лимит Hugging Face, задайте `HF_TOKEN` |

Чтобы открыть журналы сервисов, выполните `docker compose logs -f api worker agents agents-worker`.

Песочницы студенческих приложений живут час после последнего обращения (`sandbox_ttl_s` в `settings.yaml`). Если места на диске Docker мало, удалите их сразу: `docker ps -aq --filter name=skillproof-sbx- | xargs docker rm -f; docker volume ls -q --filter name=skillproof-sbx- | xargs docker volume rm -f`. Данные SkillProof не пострадают: чат по такой работе покажет, что среда остановлена, и ассистент запустит её заново.

## Для разработчиков

- Порты сервисов на `127.0.0.1`: `docker compose -f docker-compose.yml -f compose.dev.yaml up -d` (для отладки и запуска сервисов вне Docker).
- Схема системы — [`docs/architecture.md`](docs/architecture.md); сервисы — `backend/`, `agents/`, `frontend/`, `detector/` (у каждого свой README).
- Браузерные тесты с реальной моделью — [`e2e/playwright/README.md`](e2e/playwright/README.md).

### Проверка приёмки

Проверки не трогают основной стенд: они работают на отдельном e2e-стенде — те же сервисы в своём compose-проекте `skillproof-e2e` со своими базами, MinIO и Qdrant, интерфейс на http://localhost:8090. Оба стенда могут работать одновременно, если Docker хватает памяти; иначе остановите основной.

```bash
docker compose -f docker-compose.yml -f compose.e2e.yaml up -d --build   # поднять e2e-стенд
docker compose -f docker-compose.yml -f compose.e2e.yaml down -v         # стереть его данные
```

В вывод попадают только статусы.

| Что | Команда |
|---|---|
| Истории 1–5, память, права, ввод, мобильный экран, процент ИИ на экранах (Playwright, реальная модель) | `cd e2e/playwright && npm ci && npx playwright test` |
| Процент ИИ-генерации: GitHub и отчёты из `organizer-kit/files` против независимого расчёта | `uv run --project agents python e2e/tools/check_ai_detection.py --github student1=<URL> --file student2=organizer-kit/files/report-own.pdf` |
| Независимый эталон по сохранённому входу (`GET …/ai-detection/input`) | `uv run --script e2e/tools/ai_reference.py <input.json>` |
| Управляемые сбои: битый ZIP, недоступная модель, ответ 402, остановленный Qdrant, по очереди остановленные детекторы | `uv run --project agents python e2e/tools/check_failures.py` |

`check_failures.py` на время проверки перенастраивает и останавливает сервисы e2e-стенда, а в конце возвращает конфигурацию из `.env`. Ошибку 402 отдаёт локальная заглушка, так что баланс провайдера не тратится.

Тесты сервисов: `backend` (`uv run pytest`; API-тесты сами поднимают временный PostgreSQL через testcontainers, нужен Docker; `uv run pytest -m docker` — настоящая песочница), `agents` (`uv run pytest tests/unit tests/integration`; `tests/evals` — реальная модель), `detector` (`uv run pytest`; `-m real_weights` — настоящие веса), `frontend` (`pnpm typecheck && pnpm lint && pnpm test`).
