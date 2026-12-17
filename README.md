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

**Настройки.** Скопируйте шаблон и впишите провайдера модели: `cp .env.example .env`. Обязательны `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `LLM_MODEL`, `EMBEDDING_MODEL`: без них compose не стартует и называет недостающую переменную. Это единственный `.env` проекта, в git он не попадает.

Всё остальное — пароли баз и MinIO, JWT, токены между сервисами, пароли учётных записей, адреса — лежит в [`settings.yaml`](settings.yaml), в окружении `dev`. Это значения для локального стенда, они в репозитории и ничего не защищают; менять их не нужно. Секция `local` того же файла — для сервисов, запущенных вне Docker (`uv run`).

**Запуск** из корня репозитория:

```bash
docker compose up -d
```

Команда собирает образы (при первом запуске), поднимает обе базы PostgreSQL, Redis, MinIO, Qdrant, применяет миграции, запускает API, очереди, агентов, детекторы и интерфейс, засевает данные и последним запускает прокси. Когда она завершилась без ошибок, стенд готов: открывайте http://localhost:8080. Ничего вручную внутри контейнеров делать не нужно. После изменений в коде пересоберите образы: `docker compose up -d --build`.

Детекторы ИИ-генерации при первом запуске скачивают веса (~640 МБ) и становятся `healthy` позже остального стенда; приложение их не ждёт, до готовности процент покажет «Проверка недоступна».

Проверено: macOS 27 (Apple Silicon, arm64), Docker Desktop с Docker 27.0.3 и Compose v2.28.1, 2 CPU и 6 ГБ для Docker. Время запуска — в `docs/reports/` (отчёт финальной приёмки).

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

**Учебные файлы** (`organizer-kit/files`): методички `users_api_metodichka.pdf`, `memory_*.pdf`, `practice2_metodichka.pdf`; проекты `users-api-correct.zip`, `users-api-no-auth.zip`, `users-api-hash-leak.zip`, `users-api-dup-201.zip`; шаблон и решения `similarity-*.zip`; отчёты `report-*.pdf|docx|txt`. Пересборка: `agents/.venv/bin/python e2e/tools/build_organizer_kit.py`.

## Остановка и повторный запуск

```bash
docker compose stop          # остановить, данные сохраняются
docker compose up -d         # запустить снова: учётные записи, работы, оценки и профиль на месте, дублей нет
docker compose down          # удалить контейнеры, тома с данными остаются
docker compose down -v       # удалить всё, включая данные и кэш весов (следующий запуск — с нуля)
```

При частичном сбое устраните причину, о которой сообщил `docker compose up -d`, и повторите ту же команду.

## Диагностика

| Симптом | Что делать |
|---|---|
| `required variable … is missing a value` | впишите значение в `.env`, шаблон — `.env.example` |
| `port is already allocated` | освободите порт 8080 или задайте `HTTP_PORT` в `.env` |
| `service "seed" didn't complete successfully` | `docker compose logs seed`; частая причина — пароль короче 8 символов. Пароли существующих учётных записей повторный запуск не меняет |
| `service "migrate"` / `"agents-migrate"` didn't complete successfully | `docker compose logs <сервис>`. `password authentication failed` — тома баз созданы с другими паролями, чем в `settings.yaml` (например, стендом со сгенерированными секретами): `docker compose down -v` и запуск заново |
| Ассистент и проверки не работают | проверьте модель: `docker compose exec agents skillproof-agents check-provider`. `HTTP 401` — ключ, `402` — баланс, `404` — модель. Заглушки вместо модели не подключаются |
| Песочница студенческого проекта не запускается | нужен Docker с разрешёнными `--privileged` контейнерами (не rootless, не Podman). Студенческий код на хосте не запускается. Журнал: `docker compose logs worker` |
| Ошибка сборки образов | проверьте доступ к адресам из раздела «Сеть» и повторите `docker compose up -d --build` |
| Процент ИИ-генерации — «Проверка недоступна» | `docker compose ps detector-code detector-text`; причина — `docker compose logs detector-code` (или `detector-text`). Если упёрлись в лимит Hugging Face, задайте `HF_TOKEN` |

Журналы сервисов: `docker compose logs -f api worker agents agents-worker`. Состояние: `docker compose ps -a` (одноразовые задачи `migrate`, `agents-migrate`, `minio-init`, `seed` должны завершиться с кодом 0).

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
