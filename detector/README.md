# SkillProof detector

Внутренний сервис, который на CPU считает вероятность ИИ-генерации для текущей попытки (спецификация — `docs/specs/irip-final/04-ai-detection.md`). Один образ запускается двумя сервисами compose: `detector-code` (`DETECTOR_MODEL=code`) и `detector-text` (`DETECTOR_MODEL=text`). Каждый процесс загружает одну модель один раз. Обращается к сервису только backend, наружу порт не публикуется.

| Модель | Ревизия | Что анализирует | Рантайм |
|---|---|---|---|
| `azherali/CodeGenDetect-CodeBert` | `39c26a681546318f8c6b035ab7442f3aa4dfb363` | Python, Java, C++ | transformers + torch CPU |
| `toiletsandpaper/russian-ai-text-detector-modernbert` | `00141fe7ab18291ef0c4ab75bc00c0797e590a8b` | русский текст | onnxruntime, FP32 ONNX |

Ревизии и sha256 всех используемых файлов зафиксированы в `src/skillproof_detector/pinned.py`. Другие модели и ревизии сервис не загружает.

## Алгоритмы

**`code-v1`.** Каждый файл токенизируется без служебных токенов и режется на непересекающиеся окна по `W = 510` токенов. Последнее неполное окно тоже обрабатывается. Предел выводится из проверенного `config.json`: позиции RoBERTa начинаются с `pad_token_id + 1`, поэтому `max_position_embeddings 514 − 2 = 512` токенов вместе с `<s>` и `</s>`. При загрузке сервис проверяет, что это совпадает с `model_max_length` токенизатора и размером позиционных эмбеддингов. Окна оборачиваются в `<s>…</s>` и идут пачками (`DETECTOR_BATCH_SIZE`) с паддингом и маской внимания, в режиме eval без градиентов. Для каждого окна берётся вероятность класса 1 из softmax по двум логитам: по карточке модели 0 означает человека, 1 — машину. `config.json` без `id2label`, поэтому при загрузке проверяется ровно два класса и выход размерности 2. Победившая метка не используется. Итог считается как `Σ p_w·n_w / Σ n_w` по всем окнам всех файлов, где `n_w` — содержательные токены окна без служебных и паддинга. Например, 100 токенов с 0,2 и 300 токенов с 0,8 дают 0,65. По каждому файлу вероятность считается так же.

**`text-v1`.** Это без изменений раздел «Как пользоваться» из карточки модели, параметры берутся из `inference.json` той же ревизии. Порядок шагов:

1. Текст обрезается до `max_chars` (1 572 864).
2. По порядку применяются правила `normalize` с `re.MULTILINE`, затем `strip`.
3. Текст кодируется без служебных токенов, без усечения и паддинга.
4. Окна имеют ширину `read_length − 2 = 8190` и оборачиваются в `cls_id`/`sep_id`. Их не больше `max_windows`, сейчас это 1, так что у длинного текста берётся начало.
5. Вычисляются паддинг `pad_id`, маска и softmax. Берётся вероятность метки `labels.index("ai")`, по окнам считается среднее арифметическое.

Одно отличие от сниппета: если после нормализации не осталось токенов, сервис отвечает `422 empty_input`, а не оценивает пустое окно. Если что-то отброшено, в ответе будет `truncated: true` и `truncation_reason`: `max_chars` (сработало первым) или `max_windows`.

## API (порт 8200)

`GET /health` возвращает 200 и `{"status":"ready","model","model_id","revision","algorithm_version"}`, только когда выполнены все условия: веса проверены по sha256, модель загружена и стартовый тестовый расчёт прошёл. В остальных случаях ответ 503, `status` равен `loading`, `error` или `disabled`, а `reason` содержит безопасную причину без путей, токенов и содержимого. После ошибки загрузка повторяется раз в `DETECTOR_LOAD_RETRY_S`.

`POST /v1/detect` требует заголовок `Authorization: Bearer <DETECTOR_SERVICE_TOKEN>`, иначе 401 `unauthorized`. Необязательный `X-Request-ID` возвращается в ответе и попадает в логи.

Код:

```json
{"kind":"code","files":[{"path":"app/main.py","language":"python","content":"..."}]}
→ {"probability":0.734,"model_id":"...","revision":"...","algorithm_version":"code-v1","tokens":812,"windows":3,
   "files":[{"path":"app/main.py","language":"python","tokens":812,"windows":3,"probability":0.734}]}
```

`language` принимает значения `python`, `java` и `cpp`. Для файла без токенов `probability` равен `null`, и в общий итог такой файл не входит.

Текст:

```json
{"kind":"text","text":"..."}
→ {"probability":0.12,"model_id":"...","revision":"...","algorithm_version":"text-v1","chars_in":40000,"chars_used":33428,
   "tokens_total":9800,"tokens_used":8190,"windows":1,"truncated":true,"truncation_reason":"max_windows"}
```

`probability` — исходное число от 0 до 1 без округления. `chars_used` — сколько символов прочитала модель: весь текст после обрезки по `max_chars` или, если лишние окна отброшены, его доля по использованным токенам (`chars_in × tokens_used / tokens_total` после обрезки). Ошибки возвращаются в виде `{"code","detail"}`:

| HTTP | `code` | Когда |
|---|---|---|
| 400 | `kind_mismatch` | `kind` не совпадает с загруженной моделью |
| 401 | `unauthorized` | нет токена или он неверный |
| 413 | `too_large` | больше `DETECTOR_MAX_FILES` файлов или `DETECTOR_MAX_TOTAL_CHARS` символов |
| 422 | `empty_input` | после нормализации или токенизации ничего не осталось, или список файлов пуст |
| 422 | `invalid_request` | тело не соответствует схеме, например неизвестный `language` |
| 503 | `model_unavailable` | модель не готова, выключена, или предыдущий запрос занимает её дольше таймаута |
| 500 | `inference_failed` | ошибка модели или превышен `DETECTOR_TIMEOUT_S` |

Одновременно выполняется не больше одного расчёта на процесс, остальные запросы ждут в очереди. Ожидание входит в таймаут. Если таймаут превышен, расчёт прерывается: для torch между пачками, для ONNX через `RunOptions.terminate`.

## Переменные окружения

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `DETECTOR_MODEL` | обязательна | `code` или `text` |
| `DETECTOR_SERVICE_TOKEN` | обязательна | общий секрет с backend; если пуст, `/health` отвечает `error`. На стенде — `service_token` в секции `dev.detector` корневого `settings.yaml` |
| `DETECTOR_ENABLED` | `true` | `false` переводит сервис в `disabled`, веса не скачиваются |
| `HF_HOME` | `/models` в образе | кэш весов, постоянный том |
| `HF_TOKEN` | — | необязательный токен Hugging Face |
| `DETECTOR_NUM_THREADS` | `2` | `torch.set_num_threads` и `intra_op_num_threads` в ONNX |
| `DETECTOR_BATCH_SIZE` | `4` | число окон кода в одной пачке |
| `DETECTOR_MAX_FILES` | `1000` | предел числа файлов в запросе |
| `DETECTOR_MAX_TOTAL_CHARS` | `1000000` | предел символов: сумма по файлам или длина текста. Код считается примерно 0,55 с на окно 510 токенов на 2 vCPU, так что 1 млн символов кода (около 590 окон) укладывается в таймаут |
| `DETECTOR_TIMEOUT_S` | `600` | таймаут запроса |
| `DETECTOR_LOAD_RETRY_S` | `60` | пауза перед повторной загрузкой после ошибки |
| `LOG_LEVEL` | `INFO` | уровень логов |

## Кэш весов

При первом старте `huggingface_hub.snapshot_download(repo_id, revision=<sha>, allow_patterns=[зафиксированные файлы])` скачивает только нужные файлы в `HF_HOME`. Для кода это около 500 МБ, для текста около 145 МБ. Затем у каждого файла проверяется sha256. Если хэш не совпал, испорченный файл удаляется из кэша и один раз скачивается заново. При повторных стартах кэш берётся без сети (`local_files_only`), а sha256 проверяется каждый раз. Веса в репозиторий не попадают.

## Запуск и тесты

```bash
cd detector
uv sync
uv run pytest                                  # unit-тесты на поддельных моделях, без сети
HF_HOME=/tmp/hf uv run pytest -m real_weights -s   # реальные веса: сверка с независимым расчётом и сниппетом карточки
uv run ruff check src tests

docker build -t skillproof-detector .
docker run --rm -p 58201:8200 -e DETECTOR_MODEL=code -e DETECTOR_SERVICE_TOKEN=dev \
  -v skillproof-detector-cache:/models skillproof-detector
```

На Linux torch ставится из CPU-индекса PyTorch для обеих архитектур, amd64 и arm64. Колёса torch для Linux на PyPI тянут CUDA. На macOS используется колесо с PyPI. Пакет `tokenizers` зафиксирован ниже версии 1: в 1.x нет `Tokenizer.encode`, на котором построен алгоритм карточки. Это проверяет `tests/test_tokenizers_api.py`.

Логи пишутся в JSON. В них только счётчики, длительности, модель и request id, без содержимого файлов, текста работ, ссылок и секретов.
