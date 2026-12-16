# SkillProof

Платформа практических работ: преподаватель готовит задание с ИИ, студент сдаёт решение (ZIP, GitHub или документ), агенты запускают и проверяют работу в изолированной среде, преподаватель проводит защиту и ставит оценку.

## Запуск одной командой

**Что нужно заранее**

| | |
|---|---|
| Docker | Docker Desktop 4.30+ (macOS, Windows с WSL 2) или Docker Engine 27+ с Compose v2.24+ (Linux). Linux-контейнеры, разрешены `--privileged` контейнеры (rootless Docker и Podman не поддерживаются) |
| Ресурсы Docker | от 6 ГБ памяти (рекомендуется 8), от 2 CPU (рекомендуется 4), ~15 ГБ свободного диска |
| Сеть | доступ к `mirror.gcr.io`, `ghcr.io`, `pypi.org`, `download.pytorch.org`, `registry.npmjs.org`, `huggingface.co` (веса детекторов), `github.com` (сдачи через GitHub) и к API провайдера модели |
| Порт | `8080` на компьютере (меняется в `HTTP_PORT`) |
| Модель | OpenAI-совместимый провайдер: модель с вызовом инструментов и структурированным ответом, модель эмбеддингов |

**Настройки.** Скопируйте шаблон и впишите значения: `cp .env.example .env`. Обязательны `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `LLM_MODEL`, `EMBEDDING_MODEL`, `EMBEDDING_DIMENSIONS`, `SKILLPROOF_TEACHER_PASSWORD`, `SKILLPROOF_STUDENT_PASSWORD`. Служебные секреты (`JWT_SECRET`, токены сервисов, пароли баз) скрипт сгенерирует сам и допишет в `.env`. Файл `.env` не попадает в git.

**Запуск** из корня репозитория:

```bash
./start.sh
```

Признак готовности — строка **«SkillProof готов»** с адресами. Скрипт сам проверяет Docker, порт и настройки, собирает образы, поднимает обе базы PostgreSQL, Redis, MinIO, Qdrant, применяет миграции, запускает API, очереди, агентов, детекторы, интерфейс и прокси, засевает данные, проверяет реальную модель, изолированную среду и вход через прокси. Ничего вручную внутри контейнеров делать не нужно.

Проверено: macOS 27 (Apple Silicon, arm64), Docker Desktop с Docker 27.0.3 и Compose v2.28.1, 2 CPU и 6 ГБ для Docker. Время запуска — в `docs/reports/` (отчёт финальной приёмки).

## Адреса и учётные записи

| | |
|---|---|
| Компьютер | http://localhost:8080 |
| Телефон | `http://<IP компьютера>:8080` в той же Wi-Fi-сети; IP печатает `./start.sh`. Наружу публикуется только этот порт: базы, MinIO, API агентов и Docker недоступны из сети |
| Учебные файлы | http://localhost:8080/kit/ или папка [`organizer-kit/files`](organizer-kit/files) |

| Логин | Роль | Для чего |
|---|---|---|
| `teacher` | преподаватель, дисциплины «Разработка веб-API» и «Проектирование баз данных» | все истории, правила дисциплины, профиль |
| `teacher2` | преподаватель «Разработки веб-API» | проверка изоляции: правил и профиля `teacher` не видит |
| `student1` … `student8` | студенты группы ПИ-31 | сдачи. `student3`–`student5` уже сдали три работы для сравнения, `student6` — корректный проект для чата |

Пароли — значения `SKILLPROOF_TEACHER_PASSWORD` и `SKILLPROOF_STUDENT_PASSWORD` из `.env`. Они задаются при первом создании учётных записей; повторный запуск их не меняет.

**Что уже есть после запуска.** Опубликованы задания: «ЛР 3. REST API пользователей (автопроверка)», «… (разбор в чате)» с работой `student6`, «ЛР 1. Сумма положительных чисел» с шаблоном и тремя работами, «Практика 2. Время отклика веб-сервиса (отчёт)» (документ) и «Практика 3. Проект на GitHub». Правило дисциплины, задание для историй 1 и 5, чаты, сценарии, анализы, вопросы, оценки и профиль преподавателя не создаются заранее: их делают в интерфейсе.

**Учебные файлы** (`organizer-kit/files`): методички `users_api_metodichka.pdf`, `memory_*.pdf`, `practice2_metodichka.pdf`; проекты `users-api-correct.zip`, `users-api-no-auth.zip`, `users-api-hash-leak.zip`, `users-api-dup-201.zip`; шаблон и решения `similarity-*.zip`; отчёты `report-*.pdf|docx|txt`. Пересборка: `agents/.venv/bin/python e2e/tools/build_organizer_kit.py`.

## Остановка и повторный запуск

```bash
docker compose stop          # остановить, данные сохраняются
./start.sh                   # запустить снова: учётные записи, работы, оценки и профиль на месте, дублей нет
docker compose down          # удалить контейнеры, тома с данными остаются
docker compose down -v       # удалить всё, включая данные и кэш весов (следующий запуск — с нуля)
```

При частичном сбое устраните причину, о которой сообщил `./start.sh`, и повторите ту же команду.

## Диагностика

| Сообщение `./start.sh` | Что делать |
|---|---|
| «в .env не заданы: …» | впишите значения, шаблон с пояснениями — `.env.example` |
| «порт 8080 занят» | освободите порт или задайте `HTTP_PORT` в `.env` |
| «провайдер модели не прошёл проверку» | ключ, адрес, имя модели, баланс. `HTTP 401` — ключ, `402` — баланс, `404` — модель. Заглушки вместо модели не подключаются |
| «не запускает привилегированный Docker-in-Docker» | нужен Docker с разрешёнными `--privileged` контейнерами. Студенческий код на хосте не запускается |
| «сборка образов не удалась» | журнал `.skillproof/logs/build.log`; проверьте доступ к адресам из раздела «Сеть» |
| «detector-… не готов» | приложение работает, процент ИИ-генерации покажет «Проверка недоступна». Причина: `docker compose logs detector-code` (или `detector-text`). Если упёрлись в лимит Hugging Face, задайте `HF_TOKEN` |
| «засев данных не выполнен» | `docker compose logs seed`, затем `./start.sh` |

Журналы сервисов: `docker compose logs -f api worker agents agents-worker`. Состояние: `docker compose ps`.

Песочницы студенческих приложений живут час после последнего обращения (`SANDBOX_TTL_S` в `.env`). Если места на диске Docker мало, удалите их сразу: `docker ps -aq --filter name=skillproof-sbx- | xargs docker rm -f; docker volume ls -q --filter name=skillproof-sbx- | xargs docker volume rm -f`. Данные SkillProof не пострадают: чат по такой работе покажет, что среда остановлена, и ассистент запустит её заново.

## Для разработчиков

- Порты сервисов на `127.0.0.1`: `docker compose -f docker-compose.yml -f compose.dev.yaml up -d` (нужны для тестов backend и агентов).
- Схема системы — [`docs/architecture.md`](docs/architecture.md); сервисы — `backend/`, `agents/`, `frontend/`, `detector/` (у каждого свой README).
- Браузерные тесты с реальной моделью — [`e2e/playwright/README.md`](e2e/playwright/README.md).

### Проверка приёмки

Все команды запускаются после `./start.sh` на синтетических данных. Пароли берутся из `.env`, а в вывод попадают только статусы.

| Что | Команда |
|---|---|
| Истории 1–5, память, права, ввод, мобильный экран, процент ИИ на экранах (Playwright, реальная модель) | `cd e2e/playwright && npm ci && npx playwright test` |
| Процент ИИ-генерации: GitHub и отчёты из `organizer-kit/files` против независимого расчёта | `set -a; . ./.env; set +a; uv run --project agents python e2e/tools/check_ai_detection.py --github student8=<URL> --file student1=organizer-kit/files/report-own.pdf` |
| Независимый эталон по сохранённому входу (`GET …/ai-detection/input`) | `uv run --script e2e/tools/ai_reference.py <input.json>` |
| Управляемые сбои: битый ZIP, недоступная модель, ответ 402, остановленный Qdrant, по очереди остановленные детекторы | `set -a; . ./.env; set +a; uv run --project agents python e2e/tools/check_failures.py` |

`check_failures.py` на время проверки перенастраивает агентов, а в конце возвращает конфигурацию из `.env`. Ошибку 402 отдаёт локальная заглушка, так что баланс провайдера не тратится.

Тесты сервисов: `backend` (`uv run pytest`, а для API-тестов нужен PostgreSQL на `127.0.0.1:55432` из `compose.dev.yaml`; `uv run pytest -m docker` — настоящая песочница), `agents` (`uv run pytest tests/unit tests/integration`; `tests/evals` — реальная модель), `detector` (`uv run pytest`; `-m real_weights` — настоящие веса), `frontend` (`pnpm typecheck && pnpm lint && pnpm test`).
