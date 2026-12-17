# SkillProof · frontend

Next.js 16 (App Router, Turbopack) + TypeScript strict, Tailwind CSS v4, shadcn/ui (Radix), TanStack Query 5, Zustand 5, Axios, React Hook Form + Zod 4, Jest 30 + React Testing Library. Пакетный менеджер — **pnpm** (версия зафиксирована в `packageManager`, lock — `pnpm-lock.yaml`).

Требования: `docs/frontend/prd.md`, задачи: `docs/frontend/tasks.json`, макет: `docs/design/README.md`, правила работы: `CLAUDE.md`.

## Команды

```bash
corepack enable          # один раз: pnpm нужной версии
pnpm install
pnpm dev                 # http://localhost:3000, /api/* → http://localhost:8000 (rewrites)
pnpm lint                # ESLint (next + границы слоёв FSD)
pnpm typecheck           # next typegen + tsc --noEmit
pnpm test                # Jest + RTL
pnpm build               # production-сборка (output: standalone)
pnpm gen:api             # типы из ../docs/api/openapi.json → src/shared/api/schema.d.ts
pnpm check               # lint + typecheck + test + build
```

`/ui-kit` (только в `pnpm dev`) — витрина общих компонентов, сверстанных по макету. Смотрите её перед вёрсткой экрана.

### Локальная разработка с backend

- **Без Nginx**: `pnpm dev` + backend на `:8000`. REST работает через rewrites из `next.config.ts` (`API_PROXY_TARGET`, по умолчанию `http://localhost:8000`). WebSocket через rewrites не проксируется.
- **С Nginx (WS, один origin как в проде)**: `pnpm dev` + backend на `:8000` + Nginx с `../nginx/dev.conf` (команда в шапке файла), открыть http://localhost:8080.
- Backend в dev должен выставлять `COOKIE_SECURE=false`, иначе refresh-cookie не сохранится на http.

## Структура

```
app/                    маршруты Next.js — только тонкие файлы page/layout, реэкспорт из src/_pages и src/_app
  layout.tsx            шрифт Inter (latin + cyrillic), провайдеры
  page.tsx              «/» → кабинет по роли или вход
  login/, forgot-password/
  teacher/layout.tsx    CabinetLayout role="teacher" (защита + шапка)
  student/layout.tsx    CabinetLayout role="student"
  ui-kit/               витрина компонентов (dev)
src/
  _app/                 слой app FSD
    providers/          QueryClient (политика повторов), Toaster
    layouts/            CabinetLayout: RequireRole + AppHeader + выход
    styles/globals.css  дизайн-токены (CSS-переменные + @theme)
  _pages/               слой pages FSD: один слайс = один экран (login, teacher-assignment, teacher-submission, student-*, …)
  features/agent-chat/  чат с агентом: AgentChat, адаптеры эндпоинтов, useAgentChat
  entities/evidence/    подтверждения от инструментов: тип, разбор ref, EvidenceList
  shared/               инфраструктура без бизнес-логики
    api/                http-клиент, refresh-interceptor, Problem Details, типизированные apiGet/apiPost…, queryKeys, session store
    auth/               useMe, useTimeZone, useLogin, useLogout, RequireRole, GuestOnly, RoleRedirect
    ws/                 WsClient (/api/ws), useChannel, channels
    config/             API_BASE_URL, DEFAULT_TIMEZONE, routes
    lib/                cn, date (форматирование в TZ), plural (склонения), form (applyApiErrors), test (моки для тестов)
    ui/                 shadcn-компоненты, перекрашенные под макет, и общие композиции
```

Код сначала живёт в `_pages/<экран>`, а выносится ниже, только когда его реально используют несколько экранов (FSD v2.1). Уже вынесены: `features/agent-chat` (чат с агентом, экраны 3, 6а и 7) и `entities/evidence` (подтверждения от инструментов: в чате и в результатах требований). Слой `widgets` не используем — по FSD v2.1 он не рекомендуется. ESLint запрещает импорт «вверх» по слоям (`eslint.config.mjs`). Между слайсами одного слоя импорт запрещён; из слайса наружу — только через его `index.ts`.

## Конвенции для новых экранов

### Страница

1. Слайс `src/_pages/<screen>/` с `ui/<screen>-page.tsx` и `index.ts`; рядом `model/` (схемы форм, вычисления), `api/` (запросы экрана).
2. Маршрут: `app/<path>/page.tsx` реэкспортирует страницу и задаёт `metadata.title`. Кабинетные страницы кладите внутрь `app/teacher/…` или `app/student/…` — layout с проверкой роли и шапкой уже есть.
3. Путь добавьте в `src/shared/config/routes.ts` и стройте ссылки через `routes.*`.
4. Каркас: `PageContainer` (ширины `wide` 1360 / `default` 1120 / `medium` 880 / `narrow` 760) → `PageHeader` (крошки, h1, бейдж, описание, действия) → `SectionCard`-ы → `BackButton`.
5. `use client` ставьте на компонент, которому нужны хуки; серверные компоненты данных пользователя не грузят (токен есть только в браузере).

### Запрос (TanStack Query)

```ts
// src/_pages/teacher-assignment/api/assignment.ts
import { apiGet, queryKeys } from "@/shared/api";

export const assignmentQuery = (id: string) => ({
  queryKey: queryKeys.teacher.assignment(id),
  queryFn: ({ signal }: { signal: AbortSignal }) =>
    apiGet("/api/teacher/assignments/{assignment_id}", { path: { assignment_id: id }, signal }),
});
// в компоненте: const query = useQuery(assignmentQuery(id));
```

- Пути, параметры и ответы типизируются из `schema.d.ts` (OpenAPI). DTO вручную не пишем; схему берём как `ApiSchema<"Me">`.
- Ключи — только из `queryKeys` (`src/shared/api/query-keys.ts`); новый ресурс добавляйте туда, повторяя путь REST.
- Состояния загрузки/ошибки/пусто — `QueryState` или `LoadingState` / `ErrorState` / `EmptyState` / `ListSkeleton` из `@/shared/ui/states`.

### Мутация

```ts
const queryClient = useQueryClient();
const publish = useMutation({
  mutationFn: () => apiPost("/api/teacher/assignments/{assignment_id}/publish", { path: { assignment_id: id } }),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignment(id) });
    toast.success("Работа опубликована");          // sonner
  },
  onError: (error) => toast.error(getErrorMessage(error)),
});
```

### Форма

- React Hook Form + `zodResolver` (Zod 4), схема — в `model/` слайса.
- Разметка — `FieldGroup` / `Field` / `FieldLabel` / `FieldError` / `FieldDescription` из `@/shared/ui/field`, поля `Input`, `Textarea`, `NativeSelect`, `Switch`, `Checkbox`.
- Ошибки сервера: `applyApiErrors(error, form.setError, { fields: [...], fieldMap, messages })` из `@/shared/lib/form` — `errors` Problem Details встают к полям, остальное в `errors.root.server` (показывайте `Alert variant="destructive"`). Пример — `src/_pages/login/ui/login-form.tsx`.
- Дедлайн вводится датой «ДД.ММ.ГГГГ»: `inputToIsoDate` / `isoDateToInput` из `@/shared/lib/date`.

### WebSocket

```ts
import { channels, useChannel } from "@/shared/ws";

useChannel(channels.submission(sid), {
  invalidate: [queryKeys.teacher.submission(sid)],
  onEvent: (e) => { if (e.event === "pipeline.log") appendLog(e.data); },   // живые потоки
});
```

- Один сокет на приложение, открывается лениво; `auth` → `subscribe`, повторный `auth` после refresh, переподключение с backoff.
- Событие — сигнал перечитать: хук инвалидирует `invalidate` на каждое событие (кроме `pipeline.log`, `message.delta`, `run.step`) и после переподключения.
- Чат с агентом руками не собирайте — используйте `AgentChat` (раздел ниже), он делает весь порядок: `GET …/chat/messages` → `chat_id` → подписка → `POST` с `client_message_id` (`createUuid()` из `@/shared/lib/uuid`) → конец по `run.finished`.

### Даты и числа

`useTimeZone()` (`@/shared/auth`) + `formatDayMonth` («18 декабря»), `formatDeadline` («18 декабря, 23:59»), `formatDateTime` («9 декабря в 21:14»), `formatFullDate`, `formatTimeLeft` («6 дней»). Склонения: `formatCount(24, WORDS.student)` → «24 студента».

### Сессия

Access-токен только в памяти (`useSessionStore`, `@/shared/api`), refresh — httpOnly-cookie. Пока сессия восстанавливается (`status: "unknown"`), запросы клиента ждут общий refresh, поэтому `CabinetLayout` рендерит страницу сразу (скрытой до проверки роли): Next 16 с `cacheComponents` требует, чтобы layout не выкидывал `children` из рендера. Interceptor на 401 делает один общий `POST /api/auth/refresh` и повторяет запрос; 401 на refresh → статус `anonymous` → `RequireRole` уводит на `/login`. Профиль — `useMe()` (кэш Query, не store). Выход — `useLogout()` (в меню под именем в шапке).

## Чат с агентом (`src/features/agent-chat`)

Один компонент для экрана 7 (AssistantAgent по сдаче) и мастера — экраны 3 и 6а (AssignmentAgent по черновику). Эндпоинты передаются адаптером, внешний вид — слотами.

```tsx
import { AgentChat, assignmentDraftChatAdapter, submissionChatAdapter } from "@/features/agent-chat";

// экран 7: колонка справа, строка ВМ для GitHub
const adapter = useMemo(() => submissionChatAdapter(sid), [sid]);
<AgentChat adapter={adapter} sandboxStatus={submission.sandbox_status} placeholder="Попросите агента проверить код…" />
// для документа вместо sandboxStatus: subtitle="Агент отвечает по документу otchet_lab3.pdf · 11 страниц"

// экран 3: основная колонка, переключатели контекста под полем ввода
const adapter = useMemo(
  () => assignmentDraftChatAdapter(id, { useMethodology, useMemory }),   // → use_methodology / use_memory в POST
  [id, useMethodology, useMemory],
);
<AgentChat
  adapter={adapter}
  variant="comfortable"
  title="Чат с ИИ"
  placeholder="Уточните или добавьте требование…"
  composerFooter={<ContextMenu />}                                          // «Контекст Методичка + память ⌄»
  onDraftUpdated={() => queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignmentDraft(id) })}
/>
```

| Проп | Назначение |
|---|---|
| `adapter` | `{ queryKey, fetchHistory, send }`. Готовые: `submissionChatAdapter(sid)`, `assignmentDraftChatAdapter(id, { useMethodology, useMemory })`. Свой — для нового чата. `queryKey` должен быть стабильным, сам адаптер можно пересоздавать (берётся последний) |
| `variant` | `compact` (экран 7: пузыри 10/14, поле + квадратная кнопка) или `comfortable` (экран 3: пузыри 12/16, поле-капсула с иконкой Enter) |
| `title`, `subtitle`, `headerActions` | шапка карточки |
| `sandboxStatus` | REST-статус ВМ (`TeacherSubmission.sandbox_status`). Если проп передан, под заголовком строка ВМ; события `sandbox.status` обновляют её до следующего ответа REST |
| `placeholder`, `suggestions`, `emptyState` | поле ввода; подсказки-запросы и текст пустого чата |
| `composerFooter` | слот под полем ввода (переключатели) |
| `renderMessageFooter(message)` | дополнение к ответу ассистента из истории (например, кнопка по `message.draft`) |
| `onEvent`, `onDraftUpdated`, `onRunFinished` | события канала: любое; `draft.updated` (`{requirement_ids, question_ids, conflicts}`); конец ответа после перечитывания истории |
| `bodyClassName` | высота области сообщений (по умолчанию `max-h` 520/560 px с прокруткой) |

Как работает:

- История по REST — источник истины. Отправленное сообщение и ответ, который стримится (`message.delta`), живут как «ход» (`model/live-turns.ts`, чистый редьюсер с тестами), пока в истории не появится ответ с тем же `run_id`; после `run.finished` история перечитывается.
- Ход работы — шаги `run.step` (живой список во время ответа, свёрнутый «Ход работы · N шагов» в истории). Подтверждения (`evidence`) показываются под текстом отдельным блоком «Факты от инструментов» (`EvidenceList` из `@/entities/evidence`).
- Пока агент отвечает, ввод заблокирован («Агент отвечает…»), а история опрашивается раз в 5 с — страховка от потерянных событий сокета. Если событий нет 3 минуты, ход закрывается с пояснением и ввод разблокируется.
- Ошибка `POST` — «Не отправлено» и «Повторить» с тем же `client_message_id` (повтор не создаёт второй запуск). `run.failed` — текст ошибки в пузыре агента.
- Запуск, начатый не из этого окна (другая вкладка, «Сгенерировать ещё» в мастере), тоже показывается живым ходом.
- Ключ чата экрана 7 — id попытки: у пересдачи новый диалог, контексты сдач не смешиваются.
- Для собственной разметки есть хук `useAgentChat({ adapter, onEvent })` → `{ history, timeline, busy, send, retry, sandboxEvent }`.

## Общие компоненты (`src/shared/ui`)

| Компонент | Что по макету |
|---|---|
| `button` | `default` (синяя), `outline` («Назад», «Отмена», «Скачать»), `dashed` («Добавить требование»), `ghost` («Заменить»), `destructive` («Удалить»), `link`; высота 44, иконки через `data-icon` |
| `badge` | тона статусов `info` / `warning` / `success` / `danger` / `neutral`, `count`. Соответствие статус API → тон задаёт экран |
| `input`, `textarea`, `native-select`, `field`, `switch`, `checkbox`, `label` | поля 44px, рамка `#C9CED8`, подписи 13px |
| `table` | контейнер-карточка, шапка 12px серым, строки с разделителем `#EEF0F3`, отступы 24/16; `containerClassName` — прокрутка с залипающей шапкой (экран 6) |
| `tabs` | вкладки-подчёркивания экранов 7 и С5 (`variant="pill"` — сегменты shadcn) |
| `section-card`, `card` | белая секция 14px радиус, заголовок 16px |
| `page` | `PageContainer`, `PageHeader`, `PageTitle`, `PageBreadcrumbs`, `SectionTitle`, `Eyebrow` |
| `app-header` | шапка кабинета (логотип, имя/группа, аватар-инициалы, меню «Выйти») |
| `auth-screen`, `logo` | каркас экрана входа, логотип «Кафедра» |
| `states` | `EmptyState`, `ErrorState`, `LoadingState`, `ListSkeleton`, `QueryState` |
| `file-tile`, `numbered-list`, `back-button`, `progress` (`tone`) | плашка файла, нумерованные списки требований/вопросов, «Назад», полосы прогресса экрана 6 |
| shadcn как есть | `dialog`, `sheet` (панель фильтров 360px), `dropdown-menu`, `alert`, `avatar`, `separator`, `skeleton`, `spinner`, `sonner` |

Новые shadcn-компоненты: `pnpm exec shadcn add <name>` (попадут в `src/shared/ui`), затем подгоните классы под токены. Цвета — только токены из `globals.css` (`text-muted-foreground`, `bg-primary-soft`, `text-warning`, `border-border-subtle`…), без hex в компонентах.

## Тесты

Jest + RTL, файлы `*.test.ts(x)` рядом с кодом. Сеть — через `mockHttp` (`@/shared/lib/test/mock-http`) поверх общего Axios-клиента, рендер с изолированным QueryClient — `renderWithClient`. Пример компонентного теста — `src/_pages/login/ui/login-form.test.tsx`.

## Docker и Nginx

- `Dockerfile` — multi-stage (deps по lock-файлу → `next build` → standalone runtime под пользователем `nextjs`, порт 3000, healthcheck на `/login`). `docker build -t skillproof-frontend ./frontend`.
- Контекст сборки — только `frontend/`, поэтому `src/shared/api/schema.d.ts` хранится в репозитории: после изменения `docs/api/openapi.json` выполните `pnpm gen:api` и закоммитьте результат.
- `../nginx/nginx.conf` — прод: `/` → `frontend:3000`, `/api/` и `/api/ws` → `api:8000` (upgrade, без буферизации), `/internal/` → 404, `client_max_body_size 25m`. `../nginx/dev.conf` — то же для процессов на хосте.
