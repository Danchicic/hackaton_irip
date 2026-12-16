#!/usr/bin/env bash
# SkillProof: one command from the repository root brings up a working stand.
#   ./start.sh            preflight → build → start → migrations and seed → readiness checks → addresses
# Safe to repeat: volumes, accounts, passwords, works, grades and profiles are kept; nothing is duplicated.
# Secrets are never printed. See README.md for prerequisites, accounts and troubleshooting.
set -uo pipefail

cd "$(dirname "$0")"
ROOT=$(pwd)
ENV_FILE="$ROOT/.env"
PROJECT=${COMPOSE_PROJECT_NAME:-skillproof}
COMPOSE=(docker compose --project-directory "$ROOT" -f "$ROOT/docker-compose.yml")
T0=$(date +%s)

if [ -t 1 ]; then RED=$'\033[31m'; GREEN=$'\033[32m'; YELLOW=$'\033[33m'; BOLD=$'\033[1m'; RESET=$'\033[0m'
else RED=""; GREEN=""; YELLOW=""; BOLD=""; RESET=""; fi

step() { printf '\n%s==> %s%s  (%ss)\n' "$BOLD" "$1" "$RESET" "$(( $(date +%s) - T0 ))"; }
ok() { printf '  %sOK%s   %s\n' "$GREEN" "$RESET" "$1"; }
warn() { printf '  %sWARN%s %s\n' "$YELLOW" "$RESET" "$1"; }
die() { printf '\n%sОШИБКА:%s %s\n' "$RED" "$RESET" "$1" >&2; [ $# -gt 1 ] && printf '  Что сделать: %s\n' "$2" >&2; exit 1; }

env_get() { # value of KEY in .env (last definition, surrounding quotes removed); never printed
  [ -f "$ENV_FILE" ] || return 0
  grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
}
env_set() { # replace or append KEY=VALUE in .env
  local tmp; tmp=$(mktemp)
  grep -vE "^$1=" "$ENV_FILE" > "$tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$tmp"
  cat "$tmp" > "$ENV_FILE"; rm -f "$tmp"
}
random_secret() {
  if command -v openssl >/dev/null 2>&1; then openssl rand -hex 24
  else LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 48; fi
}
service_state() { # "<state>|<health>|<exit code>" of one compose service, empty when absent
  "${COMPOSE[@]}" ps -a --format '{{.Service}}|{{.State}}|{{.Health}}|{{.ExitCode}}' 2>/dev/null \
    | awk -F'|' -v s="$1" '$1 == s { print $2 "|" $3 "|" $4 }' | tail -n 1
}

# ---------------------------------------------------------------------------------------------------------
step "1/7 Проверка окружения"
command -v docker >/dev/null 2>&1 || die "не найдена команда docker" "установите Docker Desktop (macOS, Windows) или Docker Engine с плагином compose (Linux)"
docker info >/dev/null 2>&1 || die "Docker установлен, но демон недоступен" "запустите Docker Desktop или службу docker и проверьте права на /var/run/docker.sock"
COMPOSE_VERSION=$(docker compose version --short 2>/dev/null | sed 's/^v//') || true
[ -n "$COMPOSE_VERSION" ] || die "нет плагина docker compose v2" "установите Docker Compose v2.24 или новее"
major=${COMPOSE_VERSION%%.*}; rest=${COMPOSE_VERSION#*.}; minor=${rest%%.*}
if [ "$major" -lt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -lt 24 ]; }; then
  die "Docker Compose $COMPOSE_VERSION слишком старый" "обновите Docker Compose до v2.24 или новее"
fi
ok "Docker $(docker version --format '{{.Server.Version}}' 2>/dev/null), Compose $COMPOSE_VERSION, $(docker info --format '{{.OSType}}/{{.Architecture}}' 2>/dev/null)"
CPUS=$(docker info --format '{{.NCPU}}' 2>/dev/null || echo 0)
MEM_MB=$(( $(docker info --format '{{.MemTotal}}' 2>/dev/null || echo 0) / 1024 / 1024 ))
MEM_GB=$(awk -v m="$MEM_MB" 'BEGIN { printf "%.1f", m / 1024 }')
if [ "$MEM_MB" -lt 5600 ]; then
  die "Docker доступно ${MEM_GB} ГБ памяти, нужно не меньше 6 ГБ" "увеличьте память в настройках Docker Desktop (Resources → Memory) до 6–8 ГБ"
fi
[ "$CPUS" -ge 2 ] || warn "Docker доступно $CPUS CPU: запуск и проверки будут медленными (рекомендуется 4)"
ok "ресурсы Docker: $CPUS CPU, ${MEM_GB} ГБ памяти"
if [ "$(docker info --format '{{.OSType}}' 2>/dev/null)" != "linux" ]; then
  die "Docker работает в режиме Windows-контейнеров" "переключите Docker Desktop на Linux-контейнеры"
fi

# --- settings ---
if [ ! -f "$ENV_FILE" ]; then
  cp "$ROOT/.env.example" "$ENV_FILE"; chmod 600 "$ENV_FILE"
  die "создан файл .env из шаблона, но в нём нет настроек модели и паролей" "заполните в .env: OPENAI_BASE_URL, OPENAI_API_KEY, LLM_MODEL, EMBEDDING_MODEL, SKILLPROOF_TEACHER_PASSWORD, SKILLPROOF_STUDENT_PASSWORD — и повторите ./start.sh"
fi
missing=""
for key in OPENAI_BASE_URL OPENAI_API_KEY LLM_MODEL EMBEDDING_MODEL EMBEDDING_DIMENSIONS SKILLPROOF_TEACHER_PASSWORD SKILLPROOF_STUDENT_PASSWORD; do
  [ -n "$(env_get "$key")" ] || missing="$missing $key"
done
[ -z "$missing" ] || die "в .env не заданы:$missing" "впишите значения в .env (шаблон с пояснениями — .env.example) и повторите ./start.sh"
for key in SKILLPROOF_TEACHER_PASSWORD SKILLPROOF_STUDENT_PASSWORD; do
  value=$(env_get "$key")
  [ "${#value}" -ge 8 ] || die "$key короче 8 символов" "задайте пароль длиной от 8 символов"
done
case "$(env_get LLM_PROVIDER)" in ""|openai) ;; *) die "LLM_PROVIDER=$(env_get LLM_PROVIDER): стенд работает только с реальной моделью" "удалите LLM_PROVIDER из .env или задайте openai";; esac

volume_exists() { docker volume inspect "${PROJECT}_$1" >/dev/null 2>&1; }
generated=""
for pair in JWT_SECRET: AGENTS_SERVICE_TOKEN: DETECTOR_SERVICE_TOKEN: POSTGRES_PASSWORD:postgres-data AGENTS_POSTGRES_PASSWORD:agents-postgres-data MINIO_ROOT_PASSWORD:minio-data; do
  key=${pair%%:*}; volume=${pair#*:}
  [ -n "$(env_get "$key")" ] && continue
  if [ -n "$volume" ] && volume_exists "$volume"; then
    die "в .env нет $key, а том ${PROJECT}_$volume уже инициализирован другим паролем" "верните прежнее значение $key в .env (или удалите тома: docker compose down -v — все данные стенда будут потеряны)"
  fi
  env_set "$key" "$(random_secret)"; generated="$generated $key"
done
chmod 600 "$ENV_FILE" 2>/dev/null || true
[ -z "$generated" ] && ok "настройки .env на месте" || ok "сгенерированы и записаны в .env:$generated"

HTTP_PORT=$(env_get HTTP_PORT); HTTP_PORT=${HTTP_PORT:-8080}
if (exec 3<>"/dev/tcp/127.0.0.1/$HTTP_PORT") 2>/dev/null; then
  owner=$(docker ps --filter "publish=$HTTP_PORT" --format '{{.Names}}' | head -n 1)
  if [ "$owner" = "${PROJECT}-nginx-1" ]; then ok "порт $HTTP_PORT занят этим же стендом — перезапуск"
  else die "порт $HTTP_PORT занят ${owner:-другой программой}" "освободите порт или задайте другой HTTP_PORT в .env"; fi
else ok "порт $HTTP_PORT свободен"; fi

# ---------------------------------------------------------------------------------------------------------
step "2/7 Сборка образов (зафиксированные версии и зависимости)"
mkdir -p "$ROOT/.skillproof/logs"
BUILD_LOG="$ROOT/.skillproof/logs/build.log"
if ! "${COMPOSE[@]}" build >"$BUILD_LOG" 2>&1; then
  grep -E 'ERROR|error:|failed' "$BUILD_LOG" | tail -n 15 >&2
  die "сборка образов не удалась (полный журнал: .skillproof/logs/build.log)" "проверьте доступ к сети: mirror.gcr.io, ghcr.io, pypi.org, download.pytorch.org, registry.npmjs.org; затем повторите ./start.sh"
fi
ok "образы собраны"

# Sandboxes: the host daemon must allow privileged Docker-in-Docker (student projects never run on the host).
SANDBOX_CHECK_LOG=$(mktemp)
( docker run --rm --privileged -e DOCKER_TLS_CERTDIR= --entrypoint sh skillproof-sandbox:local -c \
    'dockerd-entrypoint.sh dockerd >/tmp/dockerd.log 2>&1 & for i in $(seq 1 90); do docker version --format "{{.Server.Version}}" >/dev/null 2>&1 && exit 0; sleep 1; done; tail -n 5 /tmp/dockerd.log; exit 1' \
    >"$SANDBOX_CHECK_LOG" 2>&1; echo "exit=$?" >>"$SANDBOX_CHECK_LOG" ) &
SANDBOX_CHECK_PID=$!

# ---------------------------------------------------------------------------------------------------------
step "3/7 Запуск сервисов, миграции и засев данных"
"${COMPOSE[@]}" up -d --remove-orphans >/dev/null 2>"$SANDBOX_CHECK_LOG.up" || { cat "$SANDBOX_CHECK_LOG.up" >&2; die "docker compose up завершился с ошибкой" "исправьте причину из вывода выше и повторите ./start.sh"; }

wait_for() { # service, wanted (healthy|exited0|running), timeout seconds, hint
  local service=$1 wanted=$2 timeout=$3 hint=$4 started now state health code
  started=$(date +%s)
  while true; do
    IFS='|' read -r state health code <<<"$(service_state "$service")"
    case "$wanted" in
      healthy) [ "$health" = "healthy" ] && return 0 ;;
      exited0) [ "$state" = "exited" ] && { [ "$code" = "0" ] && return 0; "${COMPOSE[@]}" logs --no-color --tail 30 "$service" >&2; die "одноразовая задача $service завершилась с кодом $code (журнал выше)" "$hint"; } ;;
      running) [ "$state" = "running" ] && return 0 ;;
    esac
    if [ "$state" = "exited" ] && [ "$wanted" != "exited0" ]; then
      "${COMPOSE[@]}" logs --no-color --tail 30 "$service" >&2
      die "сервис $service остановился (журнал выше)" "$hint"
    fi
    now=$(date +%s)
    if [ $(( now - started )) -ge "$timeout" ]; then
      "${COMPOSE[@]}" logs --no-color --tail 30 "$service" >&2
      die "сервис $service не готов за ${timeout} с (состояние: ${state:-нет} ${health})" "$hint"
    fi
    sleep 2
  done
}
for s in postgres redis minio agents-postgres qdrant; do wait_for "$s" healthy 120 "проверьте свободное место на диске и docker compose logs $s"; done
ok "PostgreSQL ×2, Redis, MinIO, Qdrant готовы"
wait_for minio-init exited0 120 "docker compose logs minio-init"
wait_for migrate exited0 180 "миграции backend не применились: docker compose logs migrate"
wait_for agents-migrate exited0 180 "миграции агентов не применились: docker compose logs agents-migrate"
ok "миграции backend и агентов применены"
wait_for api healthy 180 "docker compose logs api"
wait_for agents healthy 180 "docker compose logs agents"
for s in worker scheduler agents-worker frontend nginx; do wait_for "$s" running 120 "docker compose logs $s"; done
ok "API, агенты, очереди, планировщик, интерфейс и прокси запущены"
wait_for seed exited0 300 "засев данных не выполнен: docker compose logs seed; после исправления повторите ./start.sh"
"${COMPOSE[@]}" logs --no-color --no-log-prefix seed 2>/dev/null | grep -E '^(users created|assignment created|assignments kept|work submitted|works kept)' | sed 's/^/  · /'
ok "учётные записи, задания и синтетические работы на месте"

# ---------------------------------------------------------------------------------------------------------
step "4/7 Реальная модель и конфигурация сервисов"
# A freshly recreated container can be "healthy" a moment before it accepts this request: retry for a minute.
health=""
for _ in $(seq 1 12); do
  health=$("${COMPOSE[@]}" exec -T agents python -c 'import urllib.request;print(urllib.request.urlopen("http://127.0.0.1:8100/health",timeout=5).read().decode())' 2>/dev/null) && break
  sleep 5
done
case "$health" in *'"llm_provider":"openai"'*'"sandbox_client":"gateway"'*) ok "агенты: LLM_PROVIDER=openai, SANDBOX_CLIENT=gateway" ;;
  *) die "агентный сервис не в рабочем режиме (нужны LLM_PROVIDER=openai и SANDBOX_CLIENT=gateway)" "проверьте .env и docker compose logs agents" ;; esac
backend_cfg=$("${COMPOSE[@]}" exec -T api python -c 'from skillproof.config import get_settings as g;s=g();print(s.agent_client.value if hasattr(s.agent_client,"value") else s.agent_client, s.sandbox_provider.value if hasattr(s.sandbox_provider,"value") else s.sandbox_provider)' 2>/dev/null)
[ "$backend_cfg" = "http local_docker" ] && ok "backend: AGENT_CLIENT=http, SANDBOX_PROVIDER=local_docker" || die "backend не в рабочем режиме: $backend_cfg" "docker compose logs api"
"${COMPOSE[@]}" exec -T api docker version --format '{{.Server.Version}}' >/dev/null 2>&1 \
  && ok "backend управляет песочницами через Docker хоста" \
  || die "контейнер api не видит Docker хоста (/var/run/docker.sock)" "для rootless Docker или Podman нужен доступ к сокету демона; см. README → «Диагностика»"
if check=$("${COMPOSE[@]}" exec -T agents skillproof-agents check-provider 2>&1); then
  printf '%s\n' "$check" | sed 's/^/  · /'; ok "модель провайдера отвечает: инструменты, структурированный ответ, запрос рабочего размера, эмбеддинги"
else
  printf '%s\n' "$check" | sed 's/^/  · /' >&2
  die "провайдер модели не прошёл проверку (подробности выше; заглушки не подключаются)" "проверьте OPENAI_BASE_URL, OPENAI_API_KEY, LLM_MODEL, EMBEDDING_MODEL и баланс у провайдера; затем повторите ./start.sh"
fi

wait "$SANDBOX_CHECK_PID"
if grep -q '^exit=0' "$SANDBOX_CHECK_LOG"; then ok "изолированная среда: Docker-in-Docker запускается (privileged)"
else
  sed 's/^/  · /' "$SANDBOX_CHECK_LOG" >&2
  die "демон Docker не запускает привилегированный Docker-in-Docker, а студенческие проекты на хосте не запускаются" "нужен Docker Desktop или Docker Engine с разрешёнными --privileged контейнерами (не rootless, не Podman без root); см. README → «Требования»"
fi
rm -f "$SANDBOX_CHECK_LOG" "$SANDBOX_CHECK_LOG.up"

# ---------------------------------------------------------------------------------------------------------
step "5/7 Проверка через прокси"
BASE="http://127.0.0.1:$HTTP_PORT"
code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/login"); [ "$code" = 200 ] && ok "страница входа: $BASE/login" || die "страница входа отвечает HTTP $code" "docker compose logs frontend nginx"
code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/api/health"); [ "$code" = 200 ] && ok "API через прокси: /api/health" || die "API через прокси отвечает HTTP $code" "docker compose logs api nginx"
json_escape() { printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g'; }
for login in teacher student1; do
  [ "$login" = teacher ] && password=$(env_get SKILLPROOF_TEACHER_PASSWORD) || password=$(env_get SKILLPROOF_STUDENT_PASSWORD)
  body=$(printf '{"login":"%s","password":"%s"}' "$login" "$(json_escape "$password")")
  response=$(printf '%s' "$body" | curl -s -w '\n%{http_code}' -H 'Content-Type: application/json' --data-binary @- "$BASE/api/auth/login")
  code=$(printf '%s' "$response" | tail -n 1)
  if [ "$code" != 200 ]; then
    die "вход под $login не удался (HTTP $code)" "если учётные записи создавались с другим паролем, верните его в .env; пароли существующих учётных записей повторный запуск не меняет"
  fi
  token=$(printf '%s' "$response" | head -n 1 | sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p')
  limits=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $token" "$BASE/api/files/limits")
  [ "$limits" = 200 ] || die "API отклоняет токен $login (HTTP $limits)" "docker compose logs api"
  ok "вход под $login и запрос к API с токеном"
done
code=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/kit/users-api-correct.zip"); [ "$code" = 200 ] && ok "учебные файлы: $BASE/kit/" || warn "учебные файлы через прокси недоступны (HTTP $code): возьмите их из папки organizer-kit/files"

# ---------------------------------------------------------------------------------------------------------
step "6/7 Детекторы ИИ-генерации (первый запуск скачивает веса ~640 МБ)"
detectors_ok=1
for s in detector-code detector-text; do
  enabled_key=AI_DETECTION_CODE_ENABLED; [ "$s" = detector-text ] && enabled_key=AI_DETECTION_TEXT_ENABLED
  if [ "$(env_get "$enabled_key")" = "false" ]; then warn "$s выключен ($enabled_key=false): преподаватель увидит «—»"; continue; fi
  started=$(date +%s)
  while true; do
    IFS='|' read -r state health code <<<"$(service_state "$s")"
    [ "$health" = healthy ] && { ok "$s: веса проверены, тестовый расчёт выполнен ($(( $(date +%s) - started )) с)"; break; }
    if [ "$health" = unhealthy ] || [ "$state" = exited ] || [ $(( $(date +%s) - started )) -ge 900 ]; then
      reason=$("${COMPOSE[@]}" exec -T "$s" python -c 'import urllib.request,urllib.error
try: print(urllib.request.urlopen("http://127.0.0.1:8200/health",timeout=3).read().decode())
except urllib.error.HTTPError as e: print(e.read().decode())
except Exception as e: print(type(e).__name__)' 2>/dev/null | head -c 300)
      warn "$s не готов: ${reason:-$state $health}. Приложение работает, процент покажет «Проверка недоступна». Причину смотрите: docker compose logs $s"
      detectors_ok=0; break
    fi
    sleep 5
  done
done

# ---------------------------------------------------------------------------------------------------------
step "7/7 Готово"
LAN_IP=""
if command -v ipconfig >/dev/null 2>&1; then LAN_IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true); fi
if [ -z "$LAN_IP" ] && command -v hostname >/dev/null 2>&1; then LAN_IP=$(hostname -I 2>/dev/null | awk '{print $1}'); fi
cat <<EOF

  ${GREEN}${BOLD}SkillProof готов${RESET} за $(( $(date +%s) - T0 )) с. Версия: $(git rev-parse --short HEAD 2>/dev/null || echo "нет git")$(git diff --quiet HEAD 2>/dev/null || echo " + незакоммиченные изменения")

  Компьютер:  http://localhost:$HTTP_PORT
  Телефон:    http://${LAN_IP:-<IP-адрес компьютера>}:$HTTP_PORT   (та же Wi-Fi-сеть; при запросе разрешите входящие подключения)
  Файлы:      http://localhost:$HTTP_PORT/kit/   (или папка organizer-kit/files)

  Преподаватели: teacher, teacher2              пароль — SKILLPROOF_TEACHER_PASSWORD из .env
  Студенты:      student1 … student8            пароль — SKILLPROOF_STUDENT_PASSWORD из .env

  Остановить: docker compose stop        Запустить снова: ./start.sh
EOF
[ "$detectors_ok" = 1 ] || exit 3
