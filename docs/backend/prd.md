# SkillProof · Backend API — PRD и план реализации

Документ описывает основной бэкенд (код — `backend/`) для макета «Кабинет преподавателя» (20 экранов, роли «преподаватель» и «студент»). Общая схема системы — `docs/architecture.md`.

Источники и приоритет при расхождениях:

| Вопрос | Главный источник |
|---|---|
| Поведение ИИ, данные агентов, контракт с агентным сервисом | `docs/agents/*.md` (исходные спецификации), затем `docs/agents/prd.md` |
| Что видит и делает пользователь: экраны, поля, действия | макет `docs/design/` (индекс `docs/design/README.md`) и `docs/frontend/prd.md` |
| Пользовательские сценарии | `docs/use_cases.md` |

Бэкенд подстраивается под оба источника. Если он что-то в них уточняет, решение записано здесь и отмечено в разделе 14. Отличия реализации от макета перечислены в `docs/design/README.md`.

---

## 1. Границы ответственности

**Бэкенд** отвечает за:

- пользователей, роли, аутентификацию и проверку прав;
- учебную структуру: институты, курсы, группы, дисциплины, семестры, нагрузку преподавателя;
- задания и их версии: черновик, требования, вопросы, сценарии проверок, публикацию;
- файлы (методички, работы студентов, логи) в MinIO;
- сдачи и попытки сдачи, пайплайн развёртывания, жизненный цикл песочниц (ВМ);
- сравнение работ на дубликаты;
- оценки, видимость вопросов и замечаний студенту;
- доставку событий во фронтенд по WebSocket;
- вызовы агентного сервиса. Фронтенд к агентному сервису напрямую не обращается.

**Агентный сервис** (см. `docs/agents/prd.md`) генерирует требования и вопросы, проверяет сдачи, ведёт чаты, хранит правила дисциплин и профиль предпочтений преподавателя и разбирает документы (PDF, DOCX, TXT). Бэкенд сам документы не разбирает, а получает число страниц и текст через `/documents/inspect` агентного сервиса.

**Детекторы ИИ-генерации** — два внутренних сервиса (`DETECTOR_CODE_URL`, `DETECTOR_TEXT_URL`): модель для кода GitHub и модель для русского текста отчётов. Бэкенд готовит вход, вызывает их из фоновой задачи и хранит результат (раздел 8.2, `docs/specs/irip-final/04-ai-detection.md`).

**Вне объёма первой версии:** админ-панель (пользователи заводятся скриптом), вероятность ИИ-генерации для ZIP с компьютера (формат `archive`), версионирование API, рабочая реализация провайдера ВМ (будет только интерфейс и локальная реализация, см. раздел 7), повторное использование требований прошлого задания в интерфейсе (экрана нет, раздел 14).

---

## 2. Стек

| Компонент | Назначение |
|---|---|
| Python 3.14 | Язык |
| uv | Зависимости, lock-файл, запуск скриптов |
| FastAPI | HTTP API и WebSocket. Версия жёстко зафиксирована в `uv.lock` |
| Pydantic v2, pydantic-settings | Схемы API, конфигурация из переменных окружения |
| SQLAlchemy 2 (async) + asyncpg | Доступ к БД |
| Alembic | Миграции |
| PostgreSQL | Основная БД. Расширение `pg_trgm` для поиска по работам |
| PyJWT | Access-токены, внутренние токены сервисов и песочниц |
| argon2-cffi | Хеширование паролей |
| Taskiq + taskiq-redis | Фоновые задачи (пайплайн, сравнение работ, опрос агентного сервиса) и планировщик периодических задач |
| Redis | Брокер Taskiq и pub/sub для рассылки WebSocket-событий между процессами |
| MinIO (S3 API, клиент aioboto3) | Файлы |
| httpx | Клиент агентного сервиса, в том числе чтение SSE |
| dishka | DI-контейнер, общий для API, воркера и CLI |
| structlog | Основная система логирования (раздел 10) |
| typer | CLI для заведения данных |
| Docker, docker compose | Окружение разработки и поставка |
| ruff, mypy (strict), pre-commit | Качество кода |
| pytest, pytest-asyncio, testcontainers | Тесты |

---

## 3. Архитектура

### 3.1. Слои

Слоистая (onion) архитектура без ухода в hexagonal: слои верхнего уровня, внутри каждого слоя — пакеты по предметным областям. Зависимости направлены только внутрь.

```
presentation  ──►  application  ──►  domain
infrastructure ──►  application  ──►  domain
```

| Слой | Содержимое | Запрещено |
|---|---|---|
| `domain` | Сущности и value objects (`dataclass`), enum статусов, правила переходов, доменные ошибки | Импорт SQLAlchemy, FastAPI, Pydantic, любых I/O |
| `application` | Сценарии (use cases), включая оркестрацию пайплайна (этапы, статусы, `skipped`, таймауты); DTO; **абстрактные интерфейсы** (ABC): репозитории, Unit of Work, read-сервисы, файловое хранилище, провайдер песочниц, клиент агентного сервиса, сравнение работ, очередь задач, публикатор событий, хешер паролей, сервис токенов, часы | Импорт инфраструктуры, presentation и FastAPI |
| `infrastructure` | ORM-модели, реализации репозиториев и read-сервисов, MinIO, провайдеры песочниц, HTTP-клиент агентов, реализация сравнения работ, брокер Taskiq и постановка задач, Redis pub/sub, JWT, argon2, настройка structlog | Бизнес-правила, импорт presentation |
| `presentation` | FastAPI-роутеры, Pydantic-схемы запросов и ответов, WebSocket, обработчики ошибок, функции Taskiq-задач (точки входа воркера, вызывают сценарии), CLI | Бизнес-правила, прямые SQL-запросы, импорт infrastructure (только через DI) |

Корень композиции — `ioc.py`, `main.py` (API), `worker.py` (воркер и планировщик). Только эти модули знают все слои: собирают провайдеры dishka, создают приложение и регистрируют функции задач из `presentation/worker/tasks/` на брокере из `infrastructure/tasks/`.

Правила:

- Интерфейсы объявляются только через `abc.ABC` и `@abstractmethod`. `typing.Protocol` не используется. **Все** ABC лежат в `application/interfaces/`, включая read-сервисы и `SimilarityChecker`.
- Запись идёт через сценарии, репозитории и Unit of Work. ORM-модели в `infrastructure` отделены от доменных сущностей, маппинг явный и только для агрегатов записи.
- Чтение (таблицы, карточки, счётчики «18 из 24») выполняют read-сервисы (`*Queries`, ABC в `application/interfaces/queries.py`, DTO в `application/dto/`). Их реализации строят SQL с агрегатами и возвращают DTO без доменных сущностей. Так избегаем N+1 и лишнего маппинга.
- Задачи ставятся в очередь через ABC `TaskQueue` по имени задачи. Имена — константы в `application/interfaces/tasks.py`. Инфраструктура не импортирует модули задач из presentation.
- Транзакция одна на сценарий и управляется Unit of Work. Фоновые задачи ставятся в очередь после коммита.
- Pydantic используется только на границах: схемы API, настройки, контракт с агентным сервисом.

### 3.2. Структура проекта

```
backend/                   # docker-compose.yml — в корне репозитория (раздел 11)
  CLAUDE.md
  pyproject.toml  uv.lock  Dockerfile  alembic.ini  .env.example  seed.example.yaml
  migrations/
  src/skillproof/
    domain/
      identity/  academic/  assignments/  submissions/  reviews/  common/
    application/
      interfaces/          # все ABC: repositories.py, uow.py, queries.py, storage.py, sandbox.py,
                           # agents.py, similarity.py, tasks.py, events.py, security.py, clock.py
      dto/                 # DTO сценариев и read-сервисов
      identity/  academic/  assignments/  submissions/  pipeline/  reviews/  files/  memory/
    infrastructure/
      db/  (models/, repositories/, queries/, uow.py, session.py)
      storage/minio.py
      sandbox/  (local_docker.py, vm.py, gateway_tokens.py)
      agents/http_client.py
      similarity/shingles.py
      tasks/  (broker.py, taskiq_queue.py)
      events/redis_publisher.py
      security/  (jwt.py, argon2.py)
      logging.py
    presentation/
      api/  (routers/, schemas/, deps.py, errors.py, middleware.py)
      internal/  (sandbox_gateway.py)   # /internal/*, отдельный роутер
      ws/   (endpoint.py, hub.py, channels.py)
      worker/  (tasks/, schedules.py)
      cli/  (main.py)
    config.py
    ioc.py                 # провайдеры dishka
    main.py                # FastAPI app
    worker.py              # регистрация задач на брокере, точка входа воркера и планировщика
  tests/
    unit/  integration/  api/  ws/  fakes/
```

Команды этапов пайплайна (`git clone`, `docker compose build/up`) — данные сценария в `application/pipeline/`. Провайдер песочниц только их выполняет.

### 3.3. DI

dishka с тремя точками входа: FastAPI (`main.py`, `setup_dishka`), Taskiq-воркер (`worker.py`) и CLI. Скоупы: `APP` для синглтонов (движок БД, клиенты MinIO, Redis и httpx, провайдер песочниц), `REQUEST` для сессии, Unit of Work и сценариев. В тестах реализации подменяются фейками из `tests/fakes`.

### 3.4. Ошибки и формат API

- Префикс `/api`, без версионирования.
- Ошибки в формате Problem Details (RFC 9457): `type`, `title`, `status`, `detail`, `code` (машинный код, например `assignment.publish.no_requirements`), `errors` для ошибок валидации полей.
- Ошибка валидации запроса — `422 validation.failed`, в `errors` для каждого поля `field`, `code` (тип ошибки Pydantic: `missing`, `less_than_equal`…) и `message` по-русски: что исправить («Заполните поле», «Значение должно быть не больше 5»). Для оценки сообщение одно: «Выберите оценку от 1 до 5». Отклонённый запрос ничего не записывает.
- Повтор действия. Повторное нажатие и повтор после обрыва связи не создают скрытых дублей:
  - `POST /api/student/assignments/{id}/submissions` принимает заголовок `Idempotency-Key` (ключ операции «сдать», UUID клиента). Повтор с тем же ключом возвращает уже созданную попытку (`201`, заголовок `Idempotent-Replayed: true`), новую не создаёт. Ключ хранится в `submission_attempts.idempotency_key` (уникален в пределах сдачи). Осознанная пересдача — новый ключ и новая попытка. Без ключа каждый запрос — отдельная попытка.
  - Параллельные сдачи одного студента по одной работе, сохранения оценки одной сдачи, запуски «Сгенерировать ещё» и повторной проверки выполняются по очереди (advisory-блокировка PostgreSQL на транзакцию, `UnitOfWork.lock`). Оценка сохраняется одна, номера попыток идут без пропусков, вторая генерация вопросов, пока первая не закончилась, возвращает тот же `request_id`.
  - `PUT …/grade`, `PATCH` вопросов и замечаний, видимость и утверждение сценария идемпотентны по смыслу: повтор приводит к тому же состоянию.
- Доменные ошибки преобразуются в HTTP одним обработчиком в `presentation/api/errors.py`.
- Списки: `limit`/`offset`, сортировка `sort=<поле>&order=asc|desc`, в ответе `items` и `total`. Фильтрация и сортировка выполняются на сервере.
- Даты в UTC, ISO 8601. Форматирование («18 декабря») делает фронтенд в часовом поясе `APP_TIMEZONE` (по умолчанию `Europe/Moscow`), он приходит в `/api/me`.
- Дедлайн вводится датой (экраны 2 и 6а: «18.12.2026»). API принимает `deadline_date` (`YYYY-MM-DD`) и хранит `deadline_at` = 23:59:59 этой даты в `APP_TIMEZONE` (экран С3: «18 декабря, 23:59»). В ответах есть оба поля.
- Контракт публикуется как OpenAPI: `uv run skillproof openapi` пишет `docs/api/openapi.json`, фронтенд генерирует по нему типы. Файл обновляется в том же изменении, что и API.

---

## 4. Модель данных

Первичные ключи — UUID v7. У всех таблиц есть `created_at` и `updated_at`.

### 4.1. Пользователи и учебная структура

| Таблица | Ключевые поля |
|---|---|
| `users` | `login` (уникальный), `password_hash`, `full_name`, `short_name` («Анна Сергеевна»), `role` (`teacher`/`student`), `group_id` (для студентов), `is_active` |
| `refresh_tokens` | `user_id`, `token_hash`, `family_id`, `expires_at`, `revoked_at`, `replaced_by` |
| `institutes` | `code` («ИИТ»), `name` |
| `courses` | `institute_id`, `number` (3, 4) |
| `groups` | `course_id`, `name` («ИКБО-01-23», уникальный) |
| `disciplines` | `name` |
| `semesters` | `name` («Осенний семестр»), `starts_on`, `ends_on`, `is_current` |
| `teaching_loads` | `teacher_id`, `discipline_id`, `group_id`, `semester_id` — какие дисциплины и группы ведёт преподаватель |

### 4.2. Задания

Задание неизменно после публикации. Редактирование опубликованного задания (экран 6а) создаёт новую версию. Проверка сдачи всегда ссылается на конкретную опубликованную версию (требование `docs/agents/architecture.md`).

| Таблица | Ключевые поля |
|---|---|
| `assignments` | `teacher_id`, `discipline_id`, `group_id`, `semester_id`, `published_version_id` (`null`, пока задание ни разу не опубликовано), `draft_version_id`, `deleted_at` |
| `assignment_versions` | `assignment_id`, `number`, `status` (`draft`/`published`/`superseded`), `title`, `deadline_at`, `submission_format` (`github`/`archive`/`file`; `archive` — ZIP проекта с диска, развёртывается как репозиторий), `methodology_file_id`, `template_file_id` (стартовый код ZIP, `files.kind=template`; исключается при сравнении работ, раздел 8.1), `open_pool_visible`, `feedback_mode` (`manual`/`auto`, по умолчанию `manual`, выбирается на шаге 1 мастера), `published_at` |
| `requirements` | `version_id`, `position`, `text`, `check_hint` («Как проверять»), `sources` (jsonb, `kind`: `methodology`/`memory`/`chat`/`manual`/`profile`; `profile` — предпочтение из профиля, `ref` = `preference:<id>@<version>`), `updated_by` (`teacher`/`agent`) |
| `questions` | `version_id`, `kind` (`open`/`closed`), `position`, `text`, `options` (jsonb, для закрытых), `correct_option`, `reference_answer` |
| `check_scenarios` | `version_id`, `title`, `conditions`, `steps`, `expected`, `evidence_ids` (jsonb), `status` (`draft`/`approved`), `source_chat_id` — черновики сценариев из AssistantAgent (событие `draft` с `kind: "scenario"`), которые утверждает преподаватель |
| `agent_chats` | `kind` (`assignment_draft`/`submission`), `assignment_version_id` или `attempt_id`, `agent_session_id`. Сами сообщения хранит агентный сервис. Запись создаётся при первом обращении к чату (`GET …/chat/messages`), поэтому `chat_id` известен фронтенду до первого сообщения |
| `agent_requests` | Все обращения к агентам, кроме проверки: `kind` (`assignment_chat`/`assignment_questions`/`submission_chat`/`individual_questions`), `chat_id`, `attempt_id`, `review_run_id`, `client_message_id`, `idempotency_key` (уникальный), `agent_run_id` (заполняется по `run_started` или ответу `202`), `status` (пять состояний), `error`, `requested_by` |

### 4.3. Файлы

| Таблица | Ключевые поля |
|---|---|
| `files` | `bucket`, `object_key`, `original_name`, `content_type`, `size_bytes`, `sha256`, `page_count` (для PDF/DOCX/TXT, `null`, пока не известно), `kind` (`methodology`/`submission`/`submission_archive`/`project_archive`/`template`/`pipeline_log`), `uploaded_by` |

`project_archive` — ZIP проекта, загруженный студентом; `template` — ZIP стартового кода от преподавателя; `submission_archive` — снимок исходников, который создаёт сам бэкенд (`git archive` коммита или нормализованный ZIP, раздел 7.2). `sha256` отдаётся в `FileInfo`.

Файл, не привязанный к заданию или попытке за 24 часа (например, загружен на экране С4 и удалён кнопкой «Удалить» до отправки), удаляет периодическая задача `reap_orphan_files`. Отдельного эндпоинта удаления нет.

### 4.4. Сдачи, пайплайн, песочницы

| Таблица | Ключевые поля |
|---|---|
| `submissions` | `assignment_id`, `student_id` (уникальная пара), `current_attempt_id` |
| `submission_attempts` | `submission_id`, `number`, `assignment_version_id`, `kind` (`github`/`archive`/`file`), `repo_url`, `commit_sha` (фиксируется при клонировании), `archive_file_id` (проверяемый снимок исходников: `git archive` коммита или нормализованный ZIP, раздел 7.2), `file_id` (документ или исходный ZIP `project_archive`), `comment`, `submitted_at`, `status`, `idempotency_key` (ключ запроса сдачи, уникален в пределах `submission_id`, раздел 3.4) |
| `pipeline_runs` | `attempt_id`, `number` («Запустить заново» создаёт новый запуск), `status` (`queued`/`running`/`succeeded`/`failed`), `started_at`, `finished_at` |
| `pipeline_stages` | `run_id`, `code` (`clone`/`build`/`up`), `position`, `status` (`waiting`/`running`/`ok`/`failed`/`skipped`), `duration_ms`, `log_tail` (последние ~200 строк), `log_file_id` (полный лог в MinIO), `error_excerpt` |
| `sandboxes` | `attempt_id`, `provider` (`local_docker`/`vm`), `external_ref` (id контейнера или ВМ), `status` (`provisioning`/`ready`/`deployed`/`stopped`/`failed`), `workdir`, `expires_at` |

Статусы попытки и их отображение студенту:

| `submission_attempts.status` | `StudentWorkStatus` | Студент видит |
|---|---|---|
| нет попытки | `not_submitted` | Не сдано |
| `deploying` | `deploying` | Разворачивается |
| `deploy_failed` | `deploy_failed` | Не развёрнуто |
| `reviewing` (оценки нет) | `reviewing` | На проверке |
| `reviewed` (оценки нет) | `checked` | Автопроверка завершена |
| оценка выставлена | `graded` | Проверено |

Сдача документом пропускает пайплайн и сразу переходит в `reviewing`. GitHub и ZIP (`archive`) — код: проходят пайплайн и получают песочницу. Сбой ReviewAgent не блокирует выставление оценки.

Сроки сдачи (`docs/use_cases.md`, сценарий 1, шаг 6: студент пересдаёт работу, если не договорился об оценке на защите):

- первая попытка принимается до `deadline_at`;
- новая попытка после дедлайна разрешена, если у студента уже есть сдача по этому заданию;
- без сдачи до дедлайна — `409 submission.deadline_passed`, преподаватель может продлить дедлайн на экране 6а.

Оценка относится к попытке. После новой попытки прежняя оценка остаётся в истории, а статус снова «На проверке».

### 4.5. Проверка и оценка

| Таблица | Ключевые поля |
|---|---|
| `similarity_results` | `attempt_id`, `score` (0–1), `matches` (jsonb: `[{attempt_id, score, fragments: [{a: {path, start, end}, b: {path, start, end}, tokens}]}]` — файл и строки в обеих версиях), `excluded_template` |
| `review_runs` | `attempt_id`, `agent_run_id`, `idempotency_key` (уникальный), `status` (`queued`/`running`/`completed`/`partial`/`failed` — пять состояний из `docs/agents/architecture.md`), `requirements_passed`, `requirements_total`, `report` (jsonb; в нём же `scenarios` — результаты утверждённых сценариев, только преподавателю), `teacher_summary`, `partial_reason`, `error` |
| `requirement_results` | `review_run_id`, `requirement_id`, `status` (`passed`/`failed`/`not_checked`), `explanation`, `evidence` (jsonb) |
| `individual_questions` | `attempt_id`, `review_run_id`, `agent_request_id` (для «Сгенерировать ещё»), `text`, `basis`, `reference_answer`, `visible_to_student`, `edited_at` |
| `student_feedback_items` | `attempt_id`, `review_run_id`, `requirement_id`, `text`, `visible_to_student` (в режиме `auto` ставится при сохранении, в `manual` — преподавателем, как у вопросов), `edited_at` |
| `grades` | `attempt_id`, `value` (1–5), `comment`, `graded_by`, `graded_at` |
| `ai_detections` | Одна строка на попытку (`attempt_id` уникален): `assignment_version_id`, `kind` (`code`/`text`/`null` для `archive`), `status` (`pending`/`running`/`done`/`partial`/`insufficient_data`/`unsupported_language`/`not_applicable`/`disabled`/`failed`), `probability` (исходное 0–1, без округления), `percent` (0–100, только для `done`/`partial`), `model_id`, `model_revision`, `algorithm_version` (подготовка SkillProof + агрегация детектора), `input_fingerprint` (sha256 подготовленного входа), `input_object_key`, `source_sha256` (снимок или документ), `commit_sha`, `coverage` (jsonb), `reason` (безопасный текст), `attempts`, `generation` (защита от записи устаревшего результата), `next_attempt_at`, `started_at`, `checked_at`. У работ, сданных до появления расчёта, строки нет (`not_checked`, «—») |

Повторная проверка создаёт новый `review_run` и не удаляет предыдущий отчёт. Замечания прошлых проверок этой попытки, которые преподаватель не правил и не публиковал, при сохранении новой проверки удаляются: на вкладке остаются актуальные замечания, правленые и опубликованные сохраняются.

### 4.6. Вычисляемый статус работы для преподавателя

Статус в главной таблице не хранится, а вычисляется в read-сервисе:

- «Идёт приём» — дедлайн не наступил;
- «На проверке» — дедлайн прошёл, и есть сдачи без оценки;
- «Проверено» — дедлайн прошёл, все сдачи оценены.

В списке только задания с опубликованной версией (`published_version_id` не `null`). Статуса «Черновик» в макете нет. Неопубликованное задание существует только внутри мастера: «Отмена» в мастере удаляет его (раздел 5.3).

---

## 5. API по экранам

Роли: **T** — преподаватель, **S** — студент. Преподаватель видит только свои задания, студент — только опубликованные задания своей группы и свои сдачи. Владение проверяется в сценарии, а не только по роли.

### 5.1. Вход (экран 0)

| Метод | Путь | Описание |
|---|---|---|
| POST | `/api/auth/login` | `login`, `password` → `access_token` в теле, refresh-токен в httpOnly cookie |
| POST | `/api/auth/refresh` | Ротация refresh-токена → новый `access_token` в теле. Повторное использование старого токена отзывает всю цепочку (`family_id`) |
| POST | `/api/auth/logout` | Отзыв refresh-токена, cookie очищается |
| GET | `/api/me` | Профиль, роль, `short_name` (шапка преподавателя «Анна Сергеевна»), группа студента (шапка «Дмитрий Алексеев · ИКБО-01-23»), текущий семестр, `timezone` |

Access-токен живёт 15 минут, refresh — 30 дней. «Забыли пароль?» в первой версии — сброс через CLI (раздел 9), ссылка на экране 0 ведёт на статическую страницу фронтенда с инструкцией.

Сессия во фронтенде (подробно — `docs/architecture.md`, раздел «Аутентификация»):

- фронтенд и API работают на одном origin: Nginx проксирует `/api/*` и `/api/ws` в бэкенд, поэтому CORS не нужен;
- refresh-cookie: `HttpOnly; Secure; SameSite=Strict; Path=/api/auth`. В dev без HTTPS `Secure` отключается настройкой `COOKIE_SECURE=false`;
- access-токен хранится только в памяти клиента. При загрузке страницы фронтенд вызывает `/api/auth/refresh`, затем `/api/me`. Ответ `401` на `refresh` означает «нужен вход».

### 5.2. Главная преподавателя (экраны 1, 1а)

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/teacher/assignments` | `q` (поиск по названию, группе, дисциплине через `pg_trgm`), `status` (`open`/`reviewing`/`done` — «Идёт приём» / «На проверке» / «Проверено»), `discipline_id`, `group_id` (несколько), `sort` (`title`/`group`/`discipline`/`created_at`/`deadline`/`submitted`/`status`), `order`, `limit`, `offset`. Строка: название, группа, дисциплина, дата создания, дедлайн, `submitted`/`total_students`, статус. В ответе также `total` и семестр («Осенний семестр · 4 работы») |
| GET | `/api/teacher/filters` | Значения для панели фильтров: статусы, дисциплины, дерево «институт → курс → группа» по нагрузке преподавателя |
| DELETE | `/api/teacher/assignments/{id}` | Удаление из меню «Действия». Опубликованное задание удаляется мягко (студенты перестают его видеть), неопубликованное — полностью |

Счётчик кнопки «Показать: N работ» фронтенд получает тем же запросом списка с `limit=0`.

### 5.3. Мастер создания (экраны 2, 3, 3а, 4, 5)

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/teacher/teaching-load` | Дисциплины и группы для выпадающих списков, у группы — `students_count` |
| GET | `/api/files/limits` | Допустимые типы и максимальный размер по `kind` (раздел 5.6). Фронтенд берёт ограничения отсюда, а не из своих констант |
| POST | `/api/files` | Загрузка методички (multipart, `kind=methodology`) → `{id, original_name, size_bytes, sha256, page_count}` (экран 2: «lab3_metodichka.pdf · 14 страниц · загружено»). Стартовый код для формата GitHub или ZIP — `kind=template` (ZIP, проверяется как архив студента, раздел 5.6) |
| POST | `/api/teacher/assignments` | «Далее» на шаге 1: создать задание и черновик версии (`title`, `discipline_id`, `group_id`, `deadline_date`, `submission_format`, `methodology_file_id`, `template_file_id`, `feedback_mode` — по умолчанию `manual`) |
| DELETE | `/api/teacher/assignments/{id}` | «Отмена» в мастере: неопубликованное задание удаляется полностью |
| GET | `/api/teacher/assignments/{id}/draft` | Полный черновик: поля (в том числе `feedback_mode`), методичка (`original_name`, `page_count`), стартовый код `template` (`FileInfo` или `null`), группа с `students_count` (экран 5: «ИКБО-01-23 · 24 студента»), требования с источниками, вопросы, сценарии, `chat_id`, `locked_fields` (раздел 5.4) |
| PATCH | `/api/teacher/assignments/{id}/draft` | Изменение полей шага 1 (включая `feedback_mode` и `template_file_id`; `null` убирает стартовый код) и `open_pool_visible` (шаг 3). Чужой или не-`template` файл — `422 file.not_found` |
| PUT | `/api/teacher/assignments/{id}/draft` | Полная замена черновика: поля, требования и вопросы одним запросом. С `publish: true` в той же транзакции публикует версию (кнопка «Сохранить изменения» на экране 6а, раздел 5.4) |
| DELETE | `/api/teacher/assignments/{id}/draft` | «Отмена» на экране 6а: удалить черновик правки, опубликованная версия не меняется |
| POST | `/api/teacher/assignments/{id}/draft/requirements` | Добавить требование (`text`, `check_hint`, экран 3а) |
| PATCH / DELETE | `/api/teacher/assignments/{id}/draft/requirements/{rid}` | Изменить или удалить требование |
| PUT | `/api/teacher/assignments/{id}/draft/requirements/order` | Порядок требований |
| POST / PATCH / DELETE | `/api/teacher/assignments/{id}/draft/questions[/{qid}]` | То же для вопросов, `kind=open|closed` |
| GET | `/api/teacher/assignments/{id}/draft/chat/messages` | `{chat_id, items}` — история чата с AssignmentAgent через агентный сервис, формат сообщения из `docs/agents/prd.md`, раздел 8 |
| POST | `/api/teacher/assignments/{id}/draft/chat/messages` | `text`, `use_methodology`, `use_memory` (переключатель «Личностный профиль»: правила дисциплины и предпочтения профиля), `client_message_id` (UUID от фронтенда) → `202 {chat_id, client_message_id}`. Ход работы и ответ идут по WebSocket в канал `chat:{chat_id}`, `run_id` приходит в `run.started` |
| POST | `/api/teacher/assignments/{id}/draft/questions/generate` | «Сгенерировать ещё»: `kind`, `count`, `client_message_id` → `202 {chat_id, client_message_id}`. События идут в тот же канал `chat:{chat_id}`. Новые вопросы сохраняются в черновик после проверки схемы, затем приходит `draft.updated` |
| POST | `/api/teacher/assignments/{id}/publish` | «Опубликовать студентам» на шаге 4: проверка полноты (есть название, дедлайн в будущем, ≥1 требование), публикация версии. Прошлая опубликованная версия получает статус `superseded`. После коммита ставится задача `sync_memory_rules`: она передаёт контекст публикации в фоновое обновление профиля преподавателя (раздел 8) и публикацию не задерживает |

Черновики требований и вопросов от агента бэкенд сохраняет в версию сам, после проверки структуры. Если преподаватель правит черновик вручную во время ответа агента, побеждает более поздняя запись. Конфликт отдельного пункта решается по `updated_at` и `updated_by`: ручная правка не перезаписывается генерацией.

`client_message_id` генерирует фронтенд. Повторный `POST` с тем же значением не создаёт второй запуск (ключ идемпотентности `chat:{client_message_id}`), поэтому запрос можно безопасно повторить после сетевой ошибки.

### 5.4. Работа и редактирование (экраны 6, 6а)

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/teacher/assignments/{id}` | Заголовок: название, дисциплина, группа, дедлайн, формат. Счётчики «Сдано», «Ждут оценки», «Оценено». Опубликованная версия: `version_id`, `feedback_mode`, стартовый код `template`, `requirements` с источниками (блок «Критерии проверки») |
| GET | `/api/teacher/assignments/{id}/submissions` | Все студенты группы, включая не сдавших: `submission_id` (`null`, если не сдано), ФИО, дата сдачи, процент дубликата, `ai_generation_percent` и `ai_generation_status` (раздел 8.2), требования `passed/total`, оценка (`null` → «Оценить»), статус попытки. Сортировка по любому столбцу; `sort=ai_generation` — по числу в обе стороны, строки без процента (любое состояние кроме `done`/`partial` и не сдавшие) всегда последними |
| POST | `/api/teacher/assignments/{id}/draft` | Открытие экрана 6а: вернуть черновик правки, а если его нет — создать из опубликованной версии. Идемпотентно |
| GET | `/api/teacher/assignments/{id}/scenarios` | Сценарии проверок версии (блок «Сохранённые проверки» на экране 6) |
| POST | `/api/teacher/assignments/{id}/scenarios/{sid}/approve` | Утвердить черновик сценария из чата AssistantAgent (`docs/agents/assistant-agent.md`, `docs/use_cases.md`, развилка 3). Утверждённые сценарии передаются ReviewAgent в следующих проверках сдач с кодом; черновики не применяются |
| GET | `/api/teacher/assignments/{id}/similarity` | Блок «Сходство работ»: `SimilarityReport` — `template_excluded` (задан ли стартовый код), `compared` (сколько текущих сдач сравнено), `pairs` по убыванию `percent`: стороны `a`/`b` (`submission_id`, `attempt_id`, студент), `percent` (доля собственного кода без шаблона), `level`, `fragments` (файл и строки в обеих версиях). Только текущие попытки, одна пара — один раз |
| POST | `/api/teacher/assignments/{id}/similarity/run` | «Запустить сравнение»: синхронно пересчитать сходство всех текущих попыток задания → `{compared}` |

Поток экрана 6а укладывается в одно действие пользователя на каждую кнопку:

1. Открытие — `POST /draft`: идемпотентно, возвращает черновик.
2. «Сгенерировать ещё» — те же эндпоинты, что в мастере (5.3), запись идёт в черновик.
3. «Сохранить изменения» — `PUT /draft` с `publish: true`: замена и публикация одной транзакцией.
4. «Отмена» — `DELETE /draft`.

Ограничения редактирования опубликованного задания: если есть сдачи, нельзя менять дисциплину, группу и формат сдачи (`409 assignment.edit.locked_field`). Черновик возвращает их в `locked_fields`, и фронтенд блокирует эти поля. Дедлайн, требования и вопросы менять можно, новые проверки идут по новой версии.

### 5.5. Сдача студента глазами преподавателя (экран 7)

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/teacher/submissions/{sid}` | Текущая попытка: время сдачи, ссылка на репозиторий или файл (`original_name`, `page_count` — шапка чата «otchet_lab3.pdf · 11 страниц»), `commit_sha`, метрики (дубликат, его уровень «Низкий/Умеренный/Высокий», `ai_generation_percent` и `ai_generation_status`, требования), `ai_detection` — источник (`kind`), модель и ревизия, `algorithm_version`, `input_fingerprint`, `commit_sha`, охват (`coverage.code`: проверенные файлы, языки, исключения с причинами и примерами, неподдерживаемые языки, вычтен ли шаблон; `coverage.text`: извлечено, отправлено и обработано символов, доля, `source_truncated`, усечение моделью, исключённые методичка и код), `reason`, `checked_at`, `can_rerun`, результаты по каждому требованию с объяснением и подтверждениями, `scenarios` (результаты утверждённых сценариев в последней проверке: `scenario_id`, `title`, `status`, `explanation`, `evidence`), `sandbox_status` (строка «Виртуальная машина запущена · репозиторий развёрнут»), статус проверки, `chat_id` |
| GET | `/api/teacher/submissions/{sid}/attempts` | История попыток и отчётов |
| GET | `/api/teacher/submissions/{sid}/source/tree` | Просмотр кода: файлы проверенной версии (`?attempt_id=`, по умолчанию текущая попытка). Читается из `archive_file_id`, поэтому работает и после удаления песочницы. `source.version` — коммит или `sha256:<архив>` для ZIP |
| GET | `/api/teacher/submissions/{sid}/source/file` | `?path=&attempt_id=` → текст файла (`content`, `total_lines`, `truncated` — до 512 КБ, `binary`). `path` принимает и ссылку подтверждения `app/x.py:12-20`. Нет файла — `404 source.file.not_found` |
| GET | `/api/teacher/submissions/{sid}/questions` | Вкладка «Предварительные вопросы и ответы»: открытые и закрытые вопросы задания с эталонными ответами (ответы студента не собираются, раздел 14 №1) |
| GET | `/api/teacher/submissions/{sid}/individual-questions` | Вкладка «Вопросы по работе студента»: текст, основание, эталонный ответ, видимость |
| PATCH | `/api/teacher/submissions/{sid}/individual-questions/{qid}` | Правка текста, `visible_to_student` (выборочная публикация: кнопки «Изменить» и «Опубликовать только этот вопрос» у каждого вопроса) |
| POST | `/api/teacher/submissions/{sid}/individual-questions/visibility` | `{visible: bool}` для всех вопросов сразу (кнопка «Показать студенту» / «Скрыть от студента») |
| POST | `/api/teacher/submissions/{sid}/individual-questions/generate` | «Сгенерировать ещё» → `202 {request_id}`. Результат — событие `individual_questions.updated` в канале `submission:{sid}`. Пока генерация идёт, повторное нажатие возвращает тот же `request_id` |
| GET | `/api/teacher/submissions/{sid}/feedback` | Замечания студенту от ReviewAgent: требование, текст, `visible_to_student` |
| PATCH | `/api/teacher/submissions/{sid}/feedback/{fid}` | Правка текста, `visible_to_student` |
| POST | `/api/teacher/submissions/{sid}/feedback/visibility` | `{visible: bool}` для всех замечаний сразу. Устроено так же, как видимость вопросов: вкладка «Замечания студенту» на экране 7 повторяет вкладку вопросов (`docs/design/README.md`, отличия от макета) |
| PUT | `/api/teacher/submissions/{sid}/grade` | `value` 1–5, `comment`. Без `value` — `422`, в `errors` поле `value` «Выберите оценку от 1 до 5», оценка не создаётся. Повтор и параллельные запросы дают одну оценку |
| POST | `/api/teacher/submissions/{sid}/review/rerun` | Повторная проверка с новым ключом идемпотентности |
| POST | `/api/teacher/submissions/{sid}/ai-detection/rerun` | Повтор расчёта вероятности ИИ-генерации текущей попытки по сохранённому входу, без новой сдачи → `202 {status}`. Идемпотентно: идущий расчёт не перезапускается, повторный клик не создаёт второй. `409`: `ai_detection.not_applicable` (ZIP с компьютера), `ai_detection.disabled`, `ai_detection.input_missing` (снимок GitHub ещё не сохранён). Итог — `ai_detection.updated` |
| GET | `/api/teacher/submissions/{sid}/ai-detection/input` | Подготовленный вход детектора текущей попытки: `{fingerprint, algorithm_version, payload}`, где `payload` — точное тело `POST /v1/detect`, а `fingerprint` — sha256 его канонического JSON. Для проверки расчёта; `404 ai_detection.input.not_found`, пока вход не сохранён |
| GET | `/api/teacher/submissions/{sid}/chat/messages` | `{chat_id, items}` — история чата с AssistantAgent по текущей попытке, формат сообщения из `docs/agents/prd.md`, раздел 8 |
| POST | `/api/teacher/submissions/{sid}/chat/messages` | `text`, `client_message_id` → `202 {chat_id, client_message_id}`. Для GitHub и ZIP бэкенд сам ничего не разворачивает: он проверяет, жива ли песочница выбранной попытки, и передаёт агенту `sandbox` со статусом `running` или `stopped` (`stopped` — песочница истекла или удалена; если записи нет, создаётся запись `stopped` под эту попытку). Запустить выбранную версию — действие самого AssistantAgent через `POST /internal/sandboxes/{id}/deploy` (раздел 7.3), ход запуска виден в чате событиями `sandbox.status` |

Эталонные ответы, отчёт, сводка преподавателя, скрытые вопросы, скрытые замечания и всё о вероятности ИИ-генерации в студенческие ответы не попадают никогда. За это отвечают отдельные DTO для студента, а не фильтрация полей общего DTO.

### 5.6. Студент (экраны С1–С5а)

| Метод | Путь | Описание |
|---|---|---|
| GET | `/api/student/disciplines` | Карточки: дисциплина, преподаватель, сколько работ ждут сдачи, сколько всего, ближайший дедлайн, «Всё сдано» |
| GET | `/api/student/disciplines/{id}/assignments` | Работа, дедлайн, статус, пайплайн (`succeeded`/`failed`/`null`), оценка |
| GET | `/api/student/assignments/{id}` | Опубликованная версия: название, дедлайн (`deadline_at`, «18 декабря, 23:59»), формат, методичка (`original_name`, `page_count` — «Методичка · 14 страниц»), требования, открытые вопросы (если пул открыт), остаток времени, краткое состояние своей сдачи, `can_submit` |
| GET | `/api/files/limits` | Допустимые типы и максимальный размер по `kind` |
| POST | `/api/files` | Загрузка файла работы (`kind=submission`, документ, или `kind=project_archive`, ZIP проекта для формата `archive`) → `{id, original_name, size_bytes, sha256, page_count}` (экран С4а: «pr2_alekseev.pdf · 11 страниц · загружен») |
| POST | `/api/student/assignments/{id}/submissions` | `repo_url` или `file_id`, `comment` → новая попытка. Для GitHub проверяется, что URL указывает на публичный репозиторий github.com. Для `archive` нужен свой файл `kind=project_archive`, для `file` — `kind=submission`; без файла — `422 submission.file.required` («Выберите ZIP-архив проекта» / «Нужен файл работы»), попытка не создаётся. Сроки — раздел 4.4. Заголовок `Idempotency-Key`: повтор с тем же ключом возвращает созданную попытку (раздел 3.4) |
| GET | `/api/student/assignments/{id}/submission` | Текущая попытка: статус, этапы пайплайна, «Моя работа», общие вопросы, открытые студенту индивидуальные вопросы, открытые студенту замечания, оценка и комментарий, `attempts` — краткая история попыток (номер, дата, статус, оценка), `autocheck_notice` — технический сбой автопроверки и следующий шаг (`null`, если сбоя нет): проверка `failed` — «это не замечание к работе, преподаватель перезапустит проверку или оценит на защите»; при `feedback_mode=auto` и требованиях `not_checked` — что их проверит преподаватель. Причина сбоя (код, текст модели) студенту не передаётся |
| GET | `/api/student/assignments/{id}/submission/pipeline/stages/{code}/log` | Полный лог этапа |
| POST | `/api/student/assignments/{id}/submission/pipeline/rerun` | «Запустить заново» (GitHub и ZIP, только после `deploy_failed`): новый запуск для той же попытки. Для GitHub коммит берётся заново из ветки по умолчанию, для ZIP распаковывается тот же архив |
| GET | `/api/files/{id}/download` | Скачать методичку, свою работу или архив своего репозитория: проверка прав, затем содержимое файла в ответе (`200`, `Content-Disposition: attachment`). Файл идёт через тот же origin, что и интерфейс: MinIO наружу не публикуется, скачивание работает и с телефона в локальной сети |

«Моя работа» (экраны С5, С5а):

- для файла — `{file_id, original_name, size_bytes}` («pr2_alekseev.pdf · Файл · 1,2 МБ»);
- для GitHub — `repo_url` и архив `{file_id, size_bytes}` («Репозиторий · архив 2,4 МБ · Скачать»). Архив — снимок коммита, который проверялся (раздел 7.2). Пока клонирование не прошло, архива нет и кнопка «Скачать» не показывается;
- для ZIP — загруженный файл `file` и проверяемый снимок `archive` (нормализованный ZIP, раздел 7.2); `archive` равен `null`, пока этап получения исходников не прошёл.

**Ограничения файлов** (то же отдаёт `GET /api/files/limits`; значения настраиваются):

| `kind` | Типы | Размер |
|---|---|---|
| `methodology` | PDF, DOCX, TXT | до 20 МБ |
| `submission` | PDF, DOCX, TXT (`application/pdf`, `application/vnd.openxmlformats-officedocument.wordprocessingml.document`, `text/plain`) | до 20 МБ |
| `project_archive` (студент), `template` (преподаватель) | ZIP (`.zip`) | до 20 МБ (`MAX_UPLOAD_MB`); не больше `MAX_ARCHIVE_FILES` = 2000 файлов, `MAX_ARCHIVE_UNPACKED_MB` = 200 МБ после распаковки, степень сжатия одного файла не выше `MAX_ARCHIVE_RATIO` = 200 |
| `submission_archive` | создаёт только бэкенд | до 50 МБ (`MAX_REPO_ARCHIVE_MB`) |

Тип проверяется по содержимому, а не только по расширению. Ошибки: `413 file.too_large`, `415 file.unsupported_type` («Нужен архив ZIP» для архивов). ZIP проверяется по центральному каталогу и CRC до сохранения и ещё раз перед распаковкой; нарушения — `422 file.archive.*`: `corrupted`, `bad_path` (абсолютный путь или выход за каталог работы), `symlink`, `encrypted`, `too_many_files`, `too_large_unpacked`, `suspicious_ratio`, `empty`. Служебные `__MACOSX/`, `.DS_Store`, `Thumbs.db` отбрасываются, общая корневая папка срезается. Для архивов число страниц не определяется. Число страниц определяет агентный сервис (`/documents/inspect`) синхронно при загрузке с таймаутом 5 секунд. Если он не успел, `page_count = null`: фронтенд не показывает «N страниц», а задача `inspect_file` дозаполнит значение позже.

### 5.7. Правила дисциплин и профиль преподавателя (страница `/teacher/rules`, в макете экрана нет)

Страница открывается из меню шапки «Правила дисциплин» (`docs/design/README.md`). Оба ресурса — прокси к агентному сервису (`docs/agents/prd.md`, разделы 8 и 10).

| Метод | Путь | Описание |
|---|---|---|
| GET / POST / PATCH / DELETE | `/api/teacher/memory[/{rule_id}]` | Явные правила дисциплины (`discipline_id` обязателен, доступ по нагрузке — `403 memory.discipline.forbidden`). Действуют сразу во всех новых черновиках дисциплины. Старые копии требований с `source_ref` `requirement:…` в список не попадают |
| GET | `/api/teacher/profile/preferences` | Карточка «Что ИИ заметил в ваших заданиях»: `PreferenceList`. Общие предпочтения и предметные по дисциплинам нагрузки преподавателя. У предпочтения: `scope` (`general` — «Во всех ваших дисциплинах», `subject` — «Только в дисциплине …», `discipline_name`), `kind` (`formulation`/`verification`), `statement`, `applies_when`, `action`, `state` (`active` — «Учитывается», `observed` — «Замечено один раз», `suspended` — «Приостановлено»), `state_reason`, `version`, `edited_by_teacher`, `basis` — задания-основания (`assignment_title`, `discipline_name`, `version_number`), без текста переписки. Порядок: активные, замеченные, приостановленные |
| PATCH | `/api/teacher/profile/preferences/{preference_id}` | `PreferencePatch` (`statement`, `applies_when`, `action`). Исправленная формулировка становится окончательной: фоновое обновление её не перезаписывает. Нет предпочтения — `404 preference.not_found` |
| DELETE | `/api/teacher/profile/preferences/{preference_id}` | `204`. Предпочтение перестаёт влиять на новые черновики и не восстанавливается повторной обработкой старых публикаций. Опубликованные задания не меняются |

---

## 6. WebSocket

Один эндпоинт `/api/ws`. Изменения данных выполняются через REST, WebSocket только доставляет события. Так проще с правами, идемпотентностью и тестами.

**Протокол** (JSON-сообщения):

```
клиент → {"type": "auth", "token": "<access>"}            # первым сообщением, не в URL
клиент → {"type": "subscribe", "channel": "submission:<id>"}
клиент → {"type": "unsubscribe", "channel": "..."}
клиент → {"type": "ping"}
сервер → {"type": "event", "channel": "...", "event": "...", "data": {...}, "ts": "..."}
сервер → {"type": "error", "code": "...", "detail": "..."}
```

**Каналы:**

| Канал | Кто может подписаться | События |
|---|---|---|
| `submission:{id}` | студент-владелец, преподаватель задания | `submission.status_changed`, `pipeline.stage_started`, `pipeline.log` (строки лога, пачками), `pipeline.stage_finished`, `pipeline.finished`, `review.status_changed`, `grade.updated`. Только преподавателю: `individual_questions.updated`, `feedback.updated`, `ai_detection.updated`. Студенту те же два события приходят только при изменении видимости, без содержимого |
| `chat:{chat_id}` | преподаватель — владелец чата | `run.started`, `run.step` (ход работы агента), `message.delta`, `message.completed`, `draft.updated`, `scenario.drafted`, `sandbox.status`, `run.finished`, `run.failed` |
| `assignment:{id}` | преподаватель задания | `submission.updated` (обновить строку таблицы студентов) |

- Право на подписку проверяется при `subscribe`. Без `auth` в течение 10 секунд соединение закрывается.
- По истечении access-токена клиент присылает новый `auth`, без переподключения.
- Между процессами (API, воркер) события идут через Redis pub/sub. Воркер публикует, каждый экземпляр API рассылает своим подключениям.
- Гарантии доставки нет. После переподключения фронтенд перечитывает состояние по REST; всё значимое хранится в БД. События — сигнал «перечитать» (инвалидация кэша TanStack Query), а не источник данных. Исключения — `pipeline.log` и `message.delta`, они дают живой вывод.
- Порядок для чата: `chat_id` фронтенд получает из `GET …/chat/messages` или `GET …/draft`, подписывается на `chat:{chat_id}` и только потом отправляет `POST`. Так первые события не теряются.

**Служебные ответы сервера** (дополняют протокол выше): `{"type": "subscribed", "channel"}` и `{"type": "unsubscribed", "channel"}` — подтверждения, `{"type": "pong"}` — ответ на `ping`. Коды `error`: `ws.auth.required`, `ws.auth.timeout`, `auth.token.expired`, `auth.token.invalid`, `ws.auth.user_changed`, `ws.channel.invalid`, `ws.channel.forbidden`, `ws.message.invalid`, `ws.message.unknown`. После ошибки аутентификации соединение закрывается с кодом `4401`.

**Данные событий каналов `submission:{id}` и `assignment:{id}`.** Во всех событиях `submission:{id}` есть `submission_id`. Данные — сигнал «перечитать», состав минимальный:

| Событие | `data` (кроме `submission_id`) |
|---|---|
| `submission.status_changed` | `status` — статус попытки (`deploying`, `deploy_failed`, `reviewing`, `reviewed`) |
| `pipeline.stage_started`, `pipeline.stage_finished` | `stage` (`clone`/`build`/`up`), `status`, `duration_ms` |
| `pipeline.log` | `stage`, `lines` — пачка строк (не чаще раза в 0,4 с) |
| `pipeline.finished` | `status` (`succeeded`/`failed`) |
| `review.status_changed` | `status` проверки (`queued`, `running`, `completed`, `partial`, `failed`) |
| `grade.updated` | `value` |
| `individual_questions.updated`, `feedback.updated` | преподавателю — после правки, генерации (`added`, `status`) или смены видимости; студенту — только при смене видимости или правке видимого элемента, без содержимого |
| `ai_detection.updated` | только преподавателю: `status` расчёта вероятности ИИ-генерации (без числа). Вместе с ним в `assignment:{id}` уходит `submission.updated` |
| `sandbox.status` | только преподавателю: `status` (`provisioning`/`deploying`/`ready`/`failed`) — песочница чата: `ready` перед сообщением, если она уже запущена; полный ход — когда агент запускает работу через `/deploy` |
| `submission.updated` (канал `assignment:{id}`) | `submission_id`, `student_id` — только преподавателю |

Фильтрация по роли сделана в одном месте: событие, предназначенное только преподавателю, публикуется в Redis со служебным ключом `_audience: "teacher"`; процесс API доставляет его только соединениям с ролью `teacher` и удаляет ключ перед отправкой.

**Поток агентного сервиса.** Он приходит в бэкенд по SSE (так задано в `docs/agents/architecture.md`), бэкенд транслирует его в канал `chat:{chat_id}`. Во всех событиях канала есть `run_id` и `client_message_id`.

| SSE агентного сервиса (`docs/agents/prd.md`, раздел 8) | Что делает бэкенд | Событие WS |
|---|---|---|
| `run_started` | записывает `agent_run_id` в `agent_requests` | `run.started` |
| `step` | — | `run.step` |
| `message_delta` | — | `message.delta` |
| `draft` с `kind: "assignment"` | проверяет и применяет операции к черновику (раздел 5.3) | `draft.updated` (`{requirement_ids, question_ids, conflicts}`) |
| `draft` с `kind: "scenario"` | сохраняет `check_scenarios` со статусом `draft` | `scenario.drafted` (`{scenario_id}`) |
| `message_completed` | — | `message.completed` |
| `run_finished` | обновляет `agent_requests.status` | `run.finished` (`{status: completed|partial|failed, partial_reason}`) |
| `error` | записывает `agent_requests.error` | `run.failed` (`{code, message}`); затем приходит `run.finished` |
| — (событие самого бэкенда) | проверяет песочницу перед сообщением (`ready`, если запущена) и публикует ход запуска, который агент начал через шлюз `/deploy` | `sandbox.status` (`{status: provisioning|deploying|ready|failed}`) |

Фронтенд считает ответ законченным по `run.finished` и после него перечитывает историю чата по REST.

---

## 7. Песочницы и пайплайн

### 7.1. Решение по абстракции запуска

Исходная идея — один класс с методом `connect()`, который в dev-стенде пустой. Метод «подключиться» действительно есть у обеих реализаций, но это не весь жизненный цикл, поэтому в плане идея принята с изменениями:

1. **Создание и удаление — не пустые и в dev.** Студенческий проект запускается через `docker compose`, его надо где-то поднять и потом гарантированно убрать. Если локально `connect()` пустой, а работа идёт прямо на хосте, код создания, таймаутов и очистки на dev-стенде не выполняется вообще. Ошибки утечки ресурсов тогда появятся только на ВМ.
2. **«Подключиться» отделено от «создать».** Песочницу создаёт воркер пайплайна. Потом к ней обращаются другой процесс воркера (ReviewAgent) и процесс API (шлюз для чата AssistantAgent), иногда через часы. Значит, нужен метод «подключиться к уже существующей песочнице по `external_ref` из БД». Локально он почти ничего не делает, на ВМ открывает SSH-соединение. Это и есть ваш `connect()`, но в составе полного цикла.
3. **Контракт `exec`, `put_file`, `get_file` одинаков** для всех реализаций. Пайплайн и агенты не знают, где выполняются команды.

Итоговый интерфейс (в `application/interfaces/sandbox.py`):

```python
from abc import ABC, abstractmethod

class Sandbox(ABC):
    """Подключение к существующей песочнице. Используется как async-контекстный менеджер."""

    @abstractmethod
    async def exec(
        self,
        cmd: Sequence[str],
        *,
        cwd: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout_s: float,
        on_output: Callable[[str], Awaitable[None]] | None = None,  # потоковый вывод для логов
    ) -> ExecResult: ...           # exit_code, stdout/stderr (с ограничением размера), duration, timed_out

    @abstractmethod
    async def put_file(self, path: str, data: bytes) -> None: ...

    @abstractmethod
    async def get_file(self, path: str, *, max_bytes: int) -> bytes: ...

    @abstractmethod
    async def close(self) -> None: ...   # закрыть соединение, песочница остаётся жить

    async def http_request(self, request: SandboxHttpRequest) -> SandboxHttpResponse:
        """Общая реализация поверх exec: запрос к приложению студента изнутри песочницы."""

    async def __aenter__(self) -> Self: return self
    async def __aexit__(self, *exc) -> None: await self.close()


class SandboxProvider(ABC):
    @abstractmethod
    async def create(self, spec: SandboxSpec) -> SandboxRef: ...      # выделить ресурс; ref пишется в БД

    @abstractmethod
    async def connect(self, ref: SandboxRef) -> Sandbox: ...          # подключиться к существующей

    @abstractmethod
    async def destroy(self, ref: SandboxRef) -> None: ...             # идемпотентно

    @abstractmethod
    async def is_alive(self, ref: SandboxRef) -> bool: ...
```

`SandboxSpec` содержит лимиты CPU, памяти и диска, TTL и метки (`attempt_id`).

**Реализации:**

| Класс | Где | `create` | `connect` | `destroy` |
|---|---|---|---|---|
| `LocalDockerSandboxProvider` | dev-стенд | Запускает контейнер `docker:dind` с лимитами и меткой `skillproof.sandbox=<id>`. Внутри свой Docker-демон, поэтому `docker compose` студента изолирован от Docker хоста | Возвращает объект с id контейнера. Соединения не открывает: `exec` выполняется через `docker exec` | `docker rm -f` контейнера и тома |
| `VmSandboxProvider` | прод, позже | Выделяет ВМ через API облака или пул | SSH-сессия (asyncssh) | Возвращает ВМ в пул или удаляет её |

Провайдер выбирается настройкой `SANDBOX_PROVIDER=local_docker|vm`. Локальной реализации нужен доступ к Docker хоста (сокет монтируется только в контейнеры `worker` и `api` в корневом `docker-compose.yml`: `api` обслуживает шлюз `/internal/sandboxes`). При `ENV=production` локальный провайдер запрещён проверкой при старте. Dev-стенд выполняет чужой код, поэтому на нём используются только собственные и тестовые репозитории.

Тест `LocalDockerSandboxProvider` на Docker хоста — `uv run pytest -m docker`. `FakeSandboxProvider` с записанными ответами пока не сделан (раздел 14).

### 7.2. Пайплайн (GitHub и ZIP)

Taskiq-задача `run_pipeline(attempt_id, run_id)` вызывает сценарий `PipelineService.run` (`application/pipeline/runner.py`):

1. Создать песочницу (или подключиться к живой для этой попытки), записать `sandboxes`.
2. **clone**: `git clone --depth 1 <repo_url>` в `workdir`, затем `git rev-parse HEAD` → `commit_sha` в попытку. Затем `git archive --format=zip HEAD` → `get_file` → MinIO (`files.kind=submission_archive`, `attempt.archive_file_id`). Архив — снимок проверенного кода: его скачивает студент («Моя работа», экран С5) и по нему идёт сравнение на дубликаты (8.1). Архив больше `MAX_REPO_ARCHIVE_MB` — падение этапа с понятной причиной в `error_excerpt`.
   Для ZIP (`archive`) этап `clone` распаковывает архив: загруженный `project_archive` проверяется заново (раздел 5.6), нормализуется (срезается корневая папка, служебные файлы отбрасываются), в лог пишутся число файлов и их список, затем `unzip` в `workdir`. Нормализованный ZIP сохраняется как `submission_archive` в `attempt.archive_file_id`: это версия исходников (`sha256:<digest>`), её видят преподаватель, агенты и сравнение работ. Повторное развёртывание распаковывает уже сохранённый снимок. Ошибка архива — падение этапа с причиной в `error_excerpt`.
3. **build**: `docker compose build`.
4. **up**: `docker compose up -d`, затем ожидание, пока все сервисы перейдут в `running`/`healthy` (таймаут настраивается).
5. Каждый этап: статус, длительность, вывод через `on_output` → `pipeline.log` в WebSocket, хвост в `log_tail`, полный лог в MinIO, `error_excerpt` при падении. Следующие этапы после падения получают `skipped`.
6. Успех → попытка `reviewing`, ставятся задачи сравнения на дубликаты и запуска ReviewAgent. Падение → `deploy_failed`, песочница удаляется.

Таймауты по умолчанию: clone — 2 минуты, build — 10 минут, up — 3 минуты. Одновременных пайплайнов не больше `PIPELINE_CONCURRENCY` (семафор на процесс воркера плюс число процессов воркера).

Песочница после успешного развёртывания живёт `SANDBOX_TTL` (по умолчанию 4 часа; в локальном `docker-compose.yml` — 1 час, `SANDBOX_TTL_S`, чтобы песочницы не переполняли диск машины организатора) для ReviewAgent и чата AssistantAgent. Каждый вызов шлюза (7.3) продлевает `expires_at` на `SANDBOX_TTL`. Периодическая задача `reap_sandboxes` удаляет истёкшие, но не трогает песочницу, пока по её попытке есть `review_run` или `agent_requests` в состоянии `queued`/`running`. Когда преподаватель пишет в чат по удалённой песочнице, бэкенд помечает её `stopped` и передаёт агенту этот статус. Работу запускает сам AssistantAgent инструментом `app_deploy` → `POST /internal/sandboxes/{id}/deploy`: пайплайн выполняется заново на том же `commit_sha` (для ZIP — на сохранённом снимке) в песочнице с тем же `id`, ход виден в чате событиями `sandbox.status`. ReviewAgent по-прежнему получает уже развёрнутую песочницу.

### 7.3. Шлюз песочниц для агентного сервиса

`docs/agents/architecture.md` оставляет способ подключения к ВМ на контракт с бэкендом. Решение: агентный сервис не подключается к ВМ напрямую, а вызывает внутренний HTTP-шлюз бэкенда. В поле «адрес VM» бэкенд передаёт URL шлюза и токен.

| Метод | Путь | Описание |
|---|---|---|
| POST | `/internal/sandboxes/{id}/exec` | `{cmd: [argv], cwd?, timeout_s?}` → `{exit_code, stdout, stderr, timed_out, duration_ms}`. `cwd` — внутри `workdir`, таймаут не больше лимита шлюза |
| POST | `/internal/sandboxes/{id}/files/read` | `{path, max_bytes}` → `{path, content, size_bytes, truncated}` (до 512 КБ). Нет файла — `422 sandbox.file.not_found` (`404` агент читает как «нет песочницы») |
| POST | `/internal/sandboxes/{id}/files/write` | `{path, content}` → `{path, size_bytes, created}`. Создаёт или перезаписывает текстовый файл, родительские каталоги создаются. До 256 КБ, иначе `413 sandbox.file.too_large`; каталог по пути — `422 sandbox.file.is_directory` |
| POST | `/internal/sandboxes/{id}/files/delete` | `{path, recursive}` → `{path, type: file\|dir}`. Непустой каталог — только с `recursive=true`; нет пути — `422 sandbox.file.not_found` |
| POST | `/internal/sandboxes/{id}/files/list` | `{path, depth}` → `{entries: [{path, type: file\|dir, size}]}` (`size` пока `null`, без `.git`) |
| POST | `/internal/sandboxes/{id}/http` | `{method, url \| path, headers, json \| body, timeout_s}` → `{status, headers, body, elapsed_ms}`. `path` (`/health`, `:8080/health`) отсчитывается от `http://localhost` внутри песочницы. Путь без порта шлюз направляет на первый опубликованный порт из `docker compose ps` проекта (если порт 80 не опубликован); явный порт и абсолютный URL не меняются. `status=0` — приложение не ответило |
| GET | `/internal/sandboxes/{id}/logs?tail=N` | `docker compose logs` с ограничением строк (`lines` — синоним `tail`), ответ `text/plain` |
| POST | `/internal/sandboxes/{id}/deploy` | Без тела → `{sandbox_id, attempt_id, attempt_number, version, services, log_tail, duration_ms, status: deployed\|failed, reason}`. Запускает версию попытки из токена (не из запроса): пересоздаёт песочницу с тем же `id`, клонирует `commit_sha` или распаковывает снимок ZIP, `build` и `up`. `version` — `commit <sha>` или `archive sha256 <sha>`; `services` — запущенные сервисы из `docker compose ps`. Неудачный запуск — `200` со `status=failed`, `reason` и хвостом лога: это факт о среде, а не ошибка вызова. Песочница не своей попытки — `410`; запуск уже идёт — `409 sandbox.deploy_in_progress`; по попытке идёт проверка — `409 sandbox.busy`; версию нельзя развернуть заново — `409 sandbox.not_redeployable`. Ход публикуется событиями `sandbox.status` в `chat:{id}`. Пока песочница `stopped`, остальные пути шлюза отвечают `410` |

Заголовки: `Authorization: Bearer <token шлюза>`, `X-Agent-Run-ID`. Ошибки — Problem Details с `code`. Запись и удаление разрешены только внутри `workdir`, кроме самого `workdir` и `.git` (`422 sandbox.path.workdir`, `422 sandbox.path.git`): `.git` остаётся нетронутым, чтобы версия сдачи всегда определялась. Шлюз пишет в аудит путь и размер, но не содержимое файла.

`gateway_url`, который бэкенд передаёт агентам, — база конкретной песочницы: `{SANDBOX_GATEWAY_URL}/{sandbox_id}`, например `http://api:8000/internal/sandboxes/{id}` в compose (совпадает с `docs/agents/prd.md`, раздел 15, п. 6).

Что это даёт: одна реализация абстракции из 7.1 обслуживает и пайплайн, и агентов; переход на ВМ не затрагивает агентный сервис; бэкенд один раз применяет лимиты (таймауты, размер вывода, запрет записи вне `workdir`) и пишет аудит каждой команды в лог.

Доступ: JWT, подписанный бэкендом, с `sub=sandbox_id`, `attempt_id`, `aud=sandbox-gateway`, `exp`. `run_id` в токен не входит: токен выпускается до того, как агентный сервис создаст запуск. Агент передаёт `X-Agent-Run-ID` с каждым вызовом, бэкенд пишет его в аудит.

| Для чего | Срок жизни |
|---|---|
| Проверка ReviewAgent (выпускается в `start_review`) | `SANDBOX_TOKEN_TTL`, по умолчанию 6 часов — с запасом на очередь и восстановление запуска |
| Сообщение в чат AssistantAgent | 1 час, новый токен на каждое сообщение |

Шлюз проверяет не только токен: `{id}` в пути должен совпадать с `sub`, песочница — существовать, принадлежать `attempt_id` и быть в статусе `deployed`. Ответы: `401` — токен недействителен или истёк; `410 sandbox.gone` — песочница удалена; `503 sandbox.not_ready` — песочница поднимается. Агент считает все три ответа сбоем инструмента (`docs/agents/prd.md`, раздел 6).

Эндпоинты `/internal/*` не публикуются наружу: это отдельный роутер, Nginx проксирует только `/api/*`, в проде — отдельный порт или сетевое правило.

---

## 8. Интеграция с агентным сервисом

Контракт описан в `docs/agents/prd.md`, раздел 8 «API для бэкенда». Приоритет у агентной стороны: бэкенд подстраивается под её события и форматы, а менять контракт можно только в обоих документах сразу. На стороне бэкенда:

- `AgentClient` (ABC в `application/interfaces/agents.py`) и реализация `HttpAgentClient` на httpx (`AGENT_CLIENT=http`, `AGENTS_URL`). Сервисный токен — `Authorization: Bearer <AGENTS_SERVICE_TOKEN>`. `X-Request-ID` пробрасывается. Для разработки без агентов есть `FakeAgentClient` (`AGENT_CLIENT=fake`, по умолчанию): детерминированно эмулирует SSE чатов (шаги, дельты, `draft`), результат проверки (через `FAKE_REVIEW_DURATION_S` секунд), индивидуальные вопросы, память и `/documents/inspect`; состояние хранит в Redis, чтобы его видели и API, и воркер. Профиль фейк не наполняет: предпочтения появляются только в настоящем агентном сервисе.
- **Форматы, к которым подстроен бэкенд** (`docs/agents/prd.md`, раздел 15, п. 7):
  - событие `draft` с `kind: "assignment"`: `requirement_ops` — плоские операции `{op, requirement_id?, temp_id?, text, check_hint, sources}` (вложенный объект `requirement` тоже принимается); `temp_id`, `assumptions`, `requirement_ids` у вопросов бэкенд пока не использует;
  - у закрытых вопросов агент передаёт `correct_option` текстом варианта, бэкенд хранит индекс: при отправке черновика индекс превращается в текст, при приёме — текст в индекс;
  - `review_run_id` в `POST /submission-chats` передаётся, только если это UUID запуска агентов (у демо-данных его нет);
  - в сообщении чата по сдаче `submission_format` берётся из попытки (`github`/`archive`/`file`), `sandbox` передаётся для GitHub и ZIP.
- **Потерянная сессия чата.** Если агентный сервис отвечает `404 chat.not_found` на `GET …/messages` или на отправку сообщения (чаты демо-данных, созданные `FakeAgentClient`, или сброшенная БД агентов), бэкенд создаёт новую сессию (`POST /assignment-chats` или `/submission-chats`), сохраняет её в `agent_chats.agent_session_id` и возвращает пустую историю; `chat_id` не меняется. Сообщение, отправленное в потерянную сессию, один раз переотправляется в новую. `skillproof demo` при `AGENT_CLIENT=http` чатов не создаёт.
- **Ключи идемпотентности.** Их формирует бэкенд и передаёт в `Idempotency-Key` для каждой операции, создающей запуск:

  | Операция | Ключ |
  |---|---|
  | Сообщение в чат и «Сгенерировать ещё» в мастере | `chat:{client_message_id}` |
  | Проверка ReviewAgent | `review:{attempt_id}:{n}`, где `n` — номер проверки попытки |
  | «Сгенерировать ещё» индивидуальные вопросы | `iq:{agent_request_id}` |
  | Обновление профиля после публикации | `profile:{version_id}` |

- **Чаты (AssignmentAgent, AssistantAgent) и генерация вопросов в мастере.** Сценарий создаёт `agent_requests` и после коммита ставит Taskiq-задачу. Задача отправляет запрос, читает SSE и транслирует события в `chat:{chat_id}` по таблице из раздела 6. SSE читает задача, а не обработчик HTTP-запроса фронтенда: так поток не зависит от соединения пользователя. Обрыв SSE до `run_started` — повтор запроса с тем же ключом (агент вернёт уже созданный запуск). Обрыв после — чтение итога через `GET /runs/{run_id}` без повторного запуска.
- **Проверка (ReviewAgent).** Задача `start_review(attempt_id)` сначала считает сравнение на дубликаты (8.1) — его результат входит в запрос, — затем выпускает токен шлюза (7.3), отправляет запрос и получает `202 {run_id}`. Отдельная задача `compute_similarity` есть, но в основном потоке не нужна: порядок «сравнение → проверка» держит одна задача.
- **Индивидуальные вопросы «Сгенерировать ещё».** Сценарий создаёт `agent_requests` (`kind=individual_questions`), задача вызывает `/reviews/{run_id}/questions/generate` и получает `202 {run_id}`.
- **Опрос.** Периодическая задача `poll_agent_runs` (планировщик Taskiq, раз в 15 секунд) опрашивает все незавершённые `review_runs` и `agent_requests` с `kind=individual_questions`. Отчёт, вопросы и замечания сохраняются одной транзакцией, а попытка переходит из `reviewing` в `reviewed` (при любом итоге проверки, в том числе `failed`: сбой агента не блокирует оценку). После этого публикуются `review.status_changed`, `submission.status_changed` (`reviewed`) или `individual_questions.updated`, а при `feedback_mode=auto` замечания сразу становятся видимыми студенту. Замечание сохраняется только для требования этой версии со статусом `failed`: замечания к `not_checked` (сбой запуска, модели или инструмента), к `passed` и к неизвестным требованиям отбрасываются с записью в лог (`feedback_without_failed_requirement_dropped`). Студенту `reviewed` без оценки показывается как «Автопроверка завершена» (`checked`, раздел 4.4).
- **Что передаётся в проверку:** версия задания и утверждённые требования, утверждённые сценарии, режим обратной связи, формат; для GitHub — `repo_url`, `commit_sha`, `sandbox: {gateway_url, token, workdir}` (в чате AssistantAgent ещё `status: running|stopped`, см. 7.3 `/deploy`); для ZIP — `sandbox` (песочница с распакованным снимком); для файла — `{url, sha256, content_type, original_name}` (presigned-ссылка MinIO, TTL 1 час); результаты сравнения на дубликаты.
- **Методичка для AssignmentAgent** передаётся так же: `{url, sha256, content_type, original_name}`.
- **Документы.** Число страниц (`files.page_count`) и текст для сравнения работ и детектора текста бэкенд получает через `POST /documents/inspect`. Признак `text_truncated` из ответа сохраняется в `DocumentInspection` и доходит до подготовки входа детектора (раздел 8.2). Сам бэкенд документы не разбирает (раздел 1).
- **Правила дисциплины.** Явные правила преподаватель ведёт на странице «Правила дисциплин» (раздел 5.7, прокси к `/memory/rules`); `skillproof import` заводит правила из `memory_rules` в seed-файле. Копирование требований в память при публикации больше не выполняется; записи с `source_ref` `requirement:…`, созданные им раньше, остаются данными, но правилами не считаются (ни бэкендом, ни агентами).
- **Профиль преподавателя.** После публикации версии задача `sync_memory_rules(version_id)` (имя сохранено) вызывает `ProfileService.publish` (`application/memory/profile.py`): передаёт в `POST /profile/updates` контекст публикации — `teacher_id`, `discipline_id`, `assignment_id`, `version_id`, `version_number`, `session_id` чата AssignmentAgent этой версии и утверждённые требования (`id`, `text`, `check_hint`, `sources`) — и получает `202 {run_id}`. Ключ `profile:{version_id}`: повтор задачи не создаёт второй запуск. Неопубликованная версия пропускается. Переписку агентный сервис читает сам и сам решает, что попадёт в профиль (`docs/agents/prd.md`, раздел 10). Результат запуска бэкенд не опрашивает. Просмотр, правка и удаление предпочтений — раздел 5.7: `GET /profile/preferences` с `teacher_id` и `discipline_id` дисциплин нагрузки, названия заданий и дисциплин в `basis` бэкенд подставляет сам и только для заданий этого преподавателя.

### 8.1. Сравнение работ на дубликаты

Сценарий — `application/reviews/similarity.py`, интерфейс `SimilarityChecker` — `application/interfaces/similarity.py`, реализация — `infrastructure/similarity/shingles.py`. Сравнение идёт по файлам: код берётся из проверяемого снимка попытки (`archive_file_id`, раздел 7.2; только файлы с расширениями исходников, без служебных каталогов), текст документов — из `/documents/inspect` (агентный сервис кеширует его по `sha256`). Нормализация: без комментариев и пробелов, идентификаторы, числа и строки заменяются метками, поэтому переименование переменных не скрывает копию. Шинглы по 10 токенов с привязкой к файлу и строке; оценка пары — максимум из коэффициента Жаккара и доли собственного кода, совпавшего с другой работой. Против всех текущих попыток того же задания.

Шаблон исключается с обеих сторон: для GitHub и ZIP — стартовый код задания (`template_file_id`, нормализуется как архив студента), для документов — методичка. Без шаблона общий стартовый код может давать совпадения, отчёт сообщает об этом (`template_excluded=false`). Результат — `score` и до 10 совпавших фрагментов на пару, у каждого файл и строки в обеих версиях; уровень («Низкий», «Умеренный», «Высокий») по настраиваемым порогам (`SIMILARITY_MODERATE`, `SIMILARITY_HIGH`). Считается в `start_review` и по кнопке «Запустить сравнение» (раздел 5.4), отчёт по заданию — `GET …/similarity`. Результат передаётся ReviewAgent как сигнал и сам по себе на оценку не влияет: совпадение — повод обсудить решение на защите, а не вывод о списывании.

### 8.2. Вероятность ИИ-генерации

Спецификация — `docs/specs/irip-final/04-ai-detection.md`. Сценарии — `application/detection/` (`service.py`: `AiDetectionScheduler` и `AiDetectionService`; `code_input.py`, `text_input.py` — подготовка входа, чистые функции; `views.py` — карточка), правила — `domain/detection/`, интерфейс `DetectorClient` — `application/interfaces/detector.py`, реализация `HttpDetectorClient` — `infrastructure/detector/http_client.py`.

**Контракт детекторов** (сервисы `detector-code` и `detector-text`, токен `DETECTOR_SERVICE_TOKEN` в `Authorization: Bearer`): `GET /health` → `200 {status: "ready", model, model_id, revision, algorithm_version}` или `503 {status: loading|error|disabled, reason}`; `POST /v1/detect` — код `{kind: "code", files: [{path, language: python|java|cpp, content}]}` → `{probability, model_id, revision, algorithm_version, tokens, windows, files: [{path, language, tokens, windows, probability}]}`, текст `{kind: "text", text}` → `{probability, model_id, revision, algorithm_version, chars_in, chars_used, tokens_total, tokens_used, windows, truncated, truncation_reason: max_chars|max_windows|null}`; `chars_used` — символы, которые прочитала модель (при отброшенных окнах — доля по использованным токенам), из него бэкенд считает долю обработанного текста. Ошибки `{code, detail}`: `400 kind_mismatch`, `422 empty_input`, `413 too_large`, `503 model_unavailable`, `500 inference_failed`, `401`. Окна, softmax и агрегация — на стороне детектора; бэкенд не пересчитывает вероятность.

**Когда.** Строка `ai_detections` создаётся в транзакции сдачи: `file` — `pending` и задача `detect_ai_generation(attempt_id)` сразу после коммита; `github` — `pending` без `next_attempt_at` («Проверяем»), задача ставится пайплайном после этапа `clone`, когда сохранены `archive_file_id` и `commit_sha` (и при каждом повторном развёртывании, которое сохраняет новый снимок); `archive` — сразу `not_applicable`. Если клонирование не удалось и снимка нет — `failed` с причиной. Выключенный детектор (`AI_DETECTION_CODE_ENABLED`, `AI_DETECTION_TEXT_ENABLED`) — `disabled`. Задача отдельная: развёртывание, проверка ReviewAgent, вопросы и замечания её не ждут и её результат не читают. Процент не передаётся агентам и в память, не влияет на требования, статус попытки, оценку и публикацию.

**Согласованность.** Задача захватывает строку (`SELECT … FOR UPDATE`, `running`, `attempts+1`), готовит вход из сохранённого снимка, вызывает детектор и записывает итог, только если у строки тот же `generation`, что при захвате, и она всё ещё `running`. Новый снимок, повторное развёртывание и повтор преподавателем увеличивают `generation`, поэтому устаревший результат отбрасывается. Повторная доставка задачи находит строку завершённой или захваченной и ничего не делает: дублей нет (уникальный `attempt_id`). Если попытка к началу расчёта уже заменена пересдачей — `not_applicable`. Пересдача создаёт новую строку, и таблица с карточкой сразу показывают состояние новой попытки.

**Повторы.** Временные сбои (`503`, `500 inference_failed`, сеть, недоступный разбор документа или хранилище) — `pending` с `next_attempt_at` по экспоненте (`AI_DETECTION_RETRY_BASE_S` × 2ⁿ, не больше 10 минут). Периодическая задача `sweep_ai_detections` (раз в минуту) ставит в очередь просроченные повторы и захваты старше `AI_DETECTION_LEASE_S` (упавший воркер). Причина сбоя сохраняется в `reason` уже в `pending`, и карточка преподавателя показывает её сразу, без числа: «Не удалось рассчитать: … Повторим автоматически». После `AI_DETECTION_MAX_ATTEMPTS` попыток — `failed` с безопасной причиной. Неповторяемые ошибки (`413`, `400`, `401`, некорректный ответ, вероятность вне [0, 1] или не число) — сразу `failed`; `422 empty_input` — `insufficient_data`. Повтор без новой сдачи — `POST …/ai-detection/rerun` (раздел 5.5).

**Код (`github`).** Снимок `archive_file_id` читается с действующими ограничениями: не больше 5000 записей и 512 КБ на файл (как в просмотре кода), ограничения распаковки и степени сжатия `MAX_ARCHIVE_*`. Исключаются каталоги зависимостей (`node_modules`, `venv`, `.venv`, `vendor`, `third_party`, `site-packages` …), артефактов сборки (`target`, `build`, `dist`, `out`, `bin`, `obj`, `__pycache__`, `cmake-build-*`, `*.egg-info` …) и VCS; файлы с явной пометкой генератора в первых 30 строках (`@generated`, `DO NOT EDIT`, `Code generated by`, `<auto-generated`, `automatically generated`, protobuf, Django) и по имени (`*_pb2.py`, `*.pb.h/.cc`); бинарные (байт `0x00`) и пустые; всё, что не исходный код (README, документация, конфигурация). Языки: `.py` → `python`, `.java` → `java`, `.cpp .cc .cxx .c++ .hpp .hh .hxx .h++ .ipp .tpp` → `cpp`; `.h` — `cpp`, только если в снимке есть исходники C++ и нет `.c`, иначе исключается как неоднозначный. Исходники на других языках (`.c`, JavaScript, TypeScript, Go …) перечисляются в охвате и делают результат `partial`; если других нет — `unsupported_language`. Стартовый код шаблона той же версии задания (`template_file_id` версии попытки): совпавший файл исключается, в изменённом остаются все добавленные и изменённые строки (построчный diff). Только шаблон — `insufficient_data`. Код отправляется как есть (только перевод строк приводится к `\n`), без нормализации из сравнения на дубликаты. Лимит отправки — `AI_DETECTION_MAX_CODE_FILES`, `AI_DETECTION_MAX_CODE_MB`; сработавший лимит чтения или объёма — `partial`.

**Текст (`file`).** Текст из `/documents/inspect` с `text_truncated`. Удаляются служебная пометка агентного сервиса об обрезке, блоки кода (ограждения ```` ``` ````/`~~~` и подряд не меньше трёх строк кода без кириллицы) и текст методички той же версии задания, повторённый в отчёте: совпадающие после нормализации абзацы и предложения от четырёх слов. Пустой текст (скан) или меньше `AI_DETECTION_MIN_TEXT_LETTERS` букв после исключений — `insufficient_data`; кириллицы меньше половины букв — `unsupported_language`. `text_truncated` или усечение моделью (`truncated`) — `partial` с причиной.

**Вход и отпечаток.** Подготовленный вход — точное тело `POST /v1/detect`. `input_fingerprint` — sha256 канонического JSON (`sort_keys`, без пробелов, UTF-8). Документ `{fingerprint, algorithm_version, kind, payload, preparation, source}` хранится в бакете `submissions` по ключу `ai-detection/inputs/<fingerprint>.json`; его отдаёт `GET …/ai-detection/input`. Подготовка детерминирована: повтор на том же снимке даёт тот же отпечаток.

**Процент.** `percent` считается один раз при записи: вероятность проверяется на конечность и диапазон [0, 1], затем `Decimal(repr(p)) × 100` округляется до целого половиной вверх (0,734 → 73, 0,285 → 29). Настоящий `0` — число, а не «нет данных». `ai_generation_percent` в строке и в метриках карточки — `percent` для `done`/`partial`, иначе `null`.

---

## 9. Заведение данных (CLI)

Админ-панели нет. Данные заводятся скриптом:

```
uv run skillproof import --file seed.yaml        # институты, курсы, группы, дисциплины, семестры,
                                                 # преподаватели, студенты, нагрузка, memory_rules
uv run skillproof set-password --login a.ivanova # сброс пароля (сценарий «Забыли пароль?»)
uv run skillproof deactivate-user --login ...
uv run skillproof openapi                        # схема API → docs/api/openapi.json
uv run skillproof demo                           # демо-работы, сдачи, отчёты и оценки по макету (после import)
```

- `memory_rules` в seed-файле (преподаватель, дисциплина, текст) уходят в агентный сервис через `AgentClient`. Без них на демо пустая память: AssignmentAgent не сможет сказать «из вашего профиля…», как на экране 3.

- Импорт идемпотентный: upsert по естественным ключам (`login`, название группы, код института).
- Пароли из файла или сгенерированные; сгенерированные выводятся в CSV рядом с файлом импорта.
- CLI использует те же сценарии application-слоя через dishka, а не прямые SQL-запросы.
- Пример `backend/seed.example.yaml` с данными макета («ИКБО-01-23», «Веб-разработка», «Анна Сергеевна», «Дмитрий Алексеев», правила «тесты с покрытием», «запуск через Docker») лежит в репозитории и используется для dev-стенда.

---

## 10. Логирование (structlog)

structlog — единственный способ писать логи в коде (`structlog.get_logger()`); `print` и прямой `logging.getLogger` запрещены правилом ruff.

- **Настройка** в `infrastructure/logging.py`, вызывается один раз при старте API, воркера и CLI.
- **Процессоры:** `merge_contextvars`, `add_log_level`, `add_logger_name`, `TimeStamper(fmt="iso", utc=True)`, `StackInfoRenderer`, `format_exc_info`, свой процессор маскирования (ключи `password`, `token`, `authorization`, `secret`, `cookie`), затем рендерер.
- **Рендерер:** в dev `ConsoleRenderer`, в проде `JSONRenderer` (одна строка JSON на событие в stdout). Выбирается настройкой `LOG_FORMAT=console|json`.
- **Стандартный logging** (uvicorn, SQLAlchemy, Taskiq, httpx) направлен через `structlog.stdlib.ProcessorFormatter`, поэтому весь вывод в одном формате. Встроенный access-лог uvicorn отключён, вместо него своя middleware.
- **Контекст:**
  - HTTP-middleware: `request_id` (из `X-Request-ID` или новый), `method`, `path`; после аутентификации `user_id` и `role`. В конце запроса одно событие `http_request` со `status` и `duration_ms`. `X-Request-ID` возвращается в ответе.
  - WebSocket: `ws_connection_id`, `user_id`.
  - Taskiq: middleware связывает `task_name`, `task_id` и `request_id` из меток задачи (метка ставится при постановке в очередь).
  - Предметные ключи там, где известны: `assignment_id`, `attempt_id`, `pipeline_run_id`, `sandbox_id`, `agent_run_id`.
- **Имена событий** — `snake_case`, глагол в прошедшем времени: `pipeline_stage_finished`, `review_run_completed`, `sandbox_destroyed`.
- **Не логируются:** пароли, токены, содержимое файлов, исходный код студентов, полные ответы агентов. Вывод команд песочницы — только в логи пайплайна (MinIO), не в общий лог.
- Каждая команда шлюза песочниц логируется как аудит: `sandbox_id`, `agent_run_id`, команда (обрезанная), `exit_code`, длительность.

---

## 11. Окружение разработки

Один `docker-compose.yml` в корне репозитория на всю систему. Полный список сервисов и маршрутизация Nginx — в `docs/architecture.md`. Сервисы бэкенда:

| Сервис | Назначение |
|---|---|
| `api` | `uvicorn skillproof.main:app`; публичный `/api/*` и внутренний `/internal/*`. Монтирует Docker-сокет для шлюза песочниц |
| `worker` | Taskiq-воркер, точка входа `skillproof.worker`. Монтирует Docker-сокет хоста для `LocalDockerSandboxProvider` |
| `scheduler` | Планировщик Taskiq (`poll_agent_runs`, `reap_sandboxes`, `reap_orphan_files`, `sweep_ai_detections`) |
| `migrate` | Одноразовый: `uv run alembic upgrade head` |
| `postgres` | БД бэкенда |
| `redis` | Брокер и pub/sub |
| `minio`, `minio-init` | Хранилище и создание бакетов `methodology`, `submissions`, `logs`. Образ `pgsty/minio`: `minio/minio` больше не публикуется в Docker Hub |
| `detector-code`, `detector-text` | Детекторы ИИ-генерации (раздел 8.2). Бэкенду нужны `DETECTOR_CODE_URL`, `DETECTOR_TEXT_URL`, `DETECTOR_SERVICE_TOKEN`, `AI_DETECTION_CODE_ENABLED`, `AI_DETECTION_TEXT_ENABLED` (по умолчанию выключены) |
| `agents`, `agents-worker`, `agents-postgres`, `qdrant` | Агентный сервис (см. `docs/agents/prd.md`); для разработки без агентов есть `FakeAgentClient` (`AGENT_CLIENT=fake`) |

Миграции применяются отдельной командой `uv run alembic upgrade head` (в compose — одноразовый сервис `migrate`), не при старте API.

Наружу публикуется только Nginx (`HTTP_PORT`, по умолчанию `8080`). Порты сервисов для разработки открываются на `127.0.0.1` через `compose.dev.yaml`: API `8000`, PostgreSQL `55432`, Redis `56379`, MinIO `59000` (консоль `59001`). Браузер скачивает файлы через `GET /api/files/{id}/download`, presigned-ссылки подписываются только для агентов на внутренний `S3_ENDPOINT`. Запуск для организатора — корневой `README.md` (`./start.sh`), разработка и демо-данные — `backend/README.md`.

Конфигурация только через переменные окружения (pydantic-settings), `.env.example` в репозитории.

---

## 12. Тестирование

- **unit:** доменные правила (переходы статусов, публикация, видимость вопросов) и сценарии application-слоя с фейками интерфейсов из `tests/fakes` (`FakeUoW`, `FakeSandboxProvider`, `FakeAgentClient`, `InMemoryStorage`, `FixedClock`).
- **integration:** репозитории и read-сервисы на PostgreSQL в testcontainers, MinIO и Redis в testcontainers, `LocalDockerSandboxProvider` на маленьком тестовом репозитории (помечены `@pytest.mark.docker`, запускаются отдельно).
- **api:** httpx `AsyncClient` + приложение с фейковыми внешними зависимостями; отдельный набор на права доступа: студент не видит чужие сдачи, эталонные ответы, скрытые вопросы и скрытые замечания; преподаватель не видит чужие задания; токен шлюза не работает для чужой песочницы.
- **contract:** сохранённый `docs/api/openapi.json` совпадает со сгенерированным (тест падает, если API изменили, а схему не обновили); преобразование SSE → WS по таблице из раздела 6 на записанном потоке `FakeAgentClient`.
- **ws:** подписка, отказ в чужом канале, доставка события из воркера через Redis.
- Покрытие application- и domain-слоя не ниже 80 %.

---

## 13. План работ

| Этап | Содержание | Готово, когда |
|---|---|---|
| 0. Каркас | uv-проект, структура слоёв, конфиг, structlog, dishka, Alembic, Problem Details, сервисы бэкенда в корневом docker-compose, ruff/mypy/pre-commit, `/api/health`, `skillproof openapi` | `docker compose up` поднимает всё, логи в обоих форматах, ruff и mypy проходят, `docs/api/openapi.json` создаётся |
| 1. Пользователи и структура | Модели раздела 4.1, CLI импорта, вход, refresh с ротацией, `/api/me`, проверка ролей | Вход под преподавателем и студентом из `seed.example.yaml` |
| 2. Файлы | MinIO, `POST /api/files`, `GET /api/files/limits`, скачивание по presigned-ссылке с проверкой прав, ограничения типа и размера, `reap_orphan_files` | Методичка загружается и скачивается, чужой файл — 403 |
| 3. Задания | Черновики, требования, вопросы, публикация, версии, редактирование опубликованного, главная с поиском, фильтрами, сортировкой | Экраны 1, 1а, 2–5, 3а, 6а работают без ИИ |
| 4. Студент и файловая сдача | Экраны С1–С5а для формата «файл», попытки, статусы | Студент сдаёт PDF и видит «На проверке» |
| 5. Песочницы, пайплайн, WebSocket | ABC из 7.1, `LocalDockerSandboxProvider`, пайплайн с архивом репозитория, логи, перезапуск, WebSocket и Redis pub/sub, шлюз `/internal/sandboxes` с токенами | Тестовый репозиторий разворачивается, этапы и логи приходят в реальном времени, архив скачивается; падение `up` даёт экран С5 |
| 6. Агенты | `AgentClient`, `agent_requests`, чат и генерация в мастере, SSE → WS (раздел 6), запуск и опрос ReviewAgent, отчёт и индивидуальные вопросы, замечания и их видимость, чат AssistantAgent, `/documents/inspect`, синхронизация памяти при публикации, сценарии | Сценарии «Как проверить» из `docs/agents/*-agent.md` проходят через бэкенд |
| 7. Дубликаты | `SimilarityChecker`, порог уровней, передача в ReviewAgent | Две одинаковые работы дают высокий процент, шаблон методички не учитывается |
| 8. Оценки и доводка | Оценка и комментарий, счётчики экрана 6, событие в таблицу, тесты прав доступа, нагрузочная проверка списков | Полный сценарий от создания задания до оценки на dev-стенде |

---

## 14. Открытые вопросы

Здесь макет расходится с `docs/agents/*.md` или `docs/use_cases.md`, либо чего-то не хватает. Для каждого вопроса указано решение по умолчанию, которое будет реализовано, если не решите иначе. Отличия UI от макета собраны в `docs/design/README.md`.

| # | Вопрос | По умолчанию |
|---|---|---|
| 1 | В макете (экран 7) есть письменные ответы студента на вопросы и ссылка на «неверный ответ на закрытый вопрос». В `docs/agents/architecture.md` студент отвечает устно, ответы не собираются | Как в `docs/agents/*.md`: ответы не собираются, вкладка «Предварительные вопросы» показывает вопросы задания с эталонными ответами |
| 2 | Столбец «ИИ-генерация» в макете, а в первой версии расчёта не было | Решено спецификацией `docs/specs/irip-final/04-ai-detection.md`: расчёт для `github` и `file` (раздел 8.2). Для ZIP с компьютера и работ, сданных раньше, — «—». Открыто: уровень («Умеренная») из макета не показывается, потому что у расчёта нет порогов |
| 3 | Кто реализует сравнение работ | Модуль бэкенда (раздел 8.1), текст документов — из агентного сервиса |
| 4 | Выбор режима обратной связи (`docs/use_cases.md`, шаг 4 преподавателя) в макете не показан | Поле `feedback_mode` в версии задания, по умолчанию `manual`. Выбирается на шаге 1 мастера и на экране 6а (карточки «После просмотра преподавателем» / «Автоматическая ограниченная», `docs/design/README.md`). Публикация замечаний — вкладка на экране 7 (раздел 5.5) |
| 5 | Утверждение сценариев проверок и управление памятью есть в `docs/agents/*.md` и `docs/use_cases.md`, но экранов нет | Без новых экранов: блок «Сохранённые проверки» на экране 6 (утверждение сценариев) и страница «Правила дисциплин» из меню шапки (правила и профиль, раздел 5.7). Правила вводит преподаватель или сид; предпочтения профиль выводит сам после публикаций (раздел 8) |
| 6 | Сдача после дедлайна | Первая попытка — только до дедлайна; пересдача после дедлайна разрешена (раздел 4.4, по `docs/use_cases.md`) |
| 7 | «Забыли пароль?» | Сброс через CLI, ссылка на экране ведёт на инструкцию |
| 8 | Правило вычисления статуса работы | Раздел 4.6; черновики в списке не показываются |
| 9 | Повторное использование требований прошлого задания (`docs/use_cases.md`, развилка 1) | Экрана нет. Частично покрывается правилами дисциплины и профилем: повторяющиеся уточнения из чатов двух опубликованных заданий становятся предпочтением, которое AssignmentAgent применяет в новых черновиках (`docs/agents/prd.md`, раздел 10). Сами требования прошлого задания не копируются |
| 10 | Показ студенту статусов требований (`docs/use_cases.md`, сценарий 1, шаг 4) | В макете нет. Студент видит только опубликованные замечания (они привязаны к требованиям) |
| 11 | Макет противоречив по демо-студенту: экран 7 показывает проверенную сдачу Лабораторной №3, экраны С2–С5 — несданную или упавшую на развёртывании | `skillproof demo`: у `student` (Дмитрий Алексеев) Лабораторная №3 сдана и проверена (экраны 6, 7); упавший пайплайн с `KeyError: 'DATABASE_URL'` (экран С5) — у второго синтетического студента `student2`; сдачу файлом (С3а–С5а) можно показать на Практической №2 по «Базам данных», она у `student` не сдана |
| 12 | Отдельная задача `compute_similarity` и `start_review` | Сравнение считается внутри `start_review` перед запуском агента, потому что его результат входит в запрос к ReviewAgent (раздел 8). Пересчёт по всему заданию — синхронно в запросе `POST …/similarity/run` (раздел 5.4); при большом числе сдач его стоит перенести в задачу воркера |
| 13 | Гонка параллельных `refresh` из нескольких вкладок | Повтор только что заменённого refresh-токена в течение 20 секунд не считается кражей: возвращается новый access-токен без новой cookie. Позже — отзыв всей цепочки |
| 14 | Песочницы демо-сдач | Демо создаёт записи `sandboxes` со статусом `stopped` (реальных контейнеров нет). Чат по такой сдаче получает `sandbox.status=stopped`; если агент запускает работу (`app_deploy`), синтетического репозитория нет и запуск возвращает `status=failed` — чат отвечает без ВМ (`sandbox.status=failed`) |
| 15 | `FakeSandboxProvider` для unit-тестов пайплайна (раздел 12) | Не сделан: пайплайн проверен на реальном `LocalDockerSandboxProvider` (`pytest -m docker` и ручной прогон с `octocat/Hello-World`). Этапы `build` и `up` прогнаны кодом пайплайна на синтетическом compose-проекте в песочнице `docker:27-dind` (готовность песочницы определяется по непустой версии вложенного демона: `docker info --format` возвращает 0 и без демона). Полный прогон с клоном из GitHub и проверкой ReviewAgent через шлюз не выполнялся — нужен свой тестовый репозиторий |
| 16 | Интеграционные тесты на testcontainers (раздел 12) | API-тесты используют PostgreSQL из compose-стенда и создают временную БД; без PostgreSQL они пропускаются. Redis, MinIO, агенты в API-тестах — фейки |
| 17 | Статус студента после завершения проверки | Макет (С5) знает только «Разворачивается», «Не развёрнуто», «На проверке», «Проверено» («Проверено» — выставленная оценка), а сценарий автоматической обратной связи (`docs/use_cases.md`, развилка 2) требует, чтобы студент видел окончание автопроверки. Решено изменением макета: `StudentWorkStatus.checked` — «Автопроверка завершена» для `reviewed` без оценки (раздел 4.4, `docs/design/README.md`) |
| 18 | Предметные предпочтения дисциплин, которых больше нет в нагрузке преподавателя | Бэкенд запрашивает профиль только по дисциплинам текущей нагрузки (раздел 5.7), поэтому такие предпочтения не видны и не удаляются через интерфейс, хотя в новых черновиках этих дисциплин тоже не применяются. Если нужна полная очистка профиля — отдельный запрос без фильтра по нагрузке |
