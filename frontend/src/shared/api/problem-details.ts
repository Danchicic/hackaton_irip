import { isAxiosError } from "axios";

/**
 * Ошибки API — Problem Details (RFC 9457, `docs/backend/prd.md` 3.4):
 * `type`, `title`, `status`, `detail`, `code` (машинный код), `errors` (ошибки полей).
 * Схема `ProblemDetails` есть в OpenAPI, но ответ ошибки может прийти и от Nginx/сети,
 * поэтому форма проверяется во время выполнения и сводится к удобному виду:
 * `errors` — словарь «поле → сообщения».
 */
export type FieldErrors = Record<string, string[]>;

export type ProblemDetails = {
  type?: string;
  title?: string;
  status?: number;
  detail?: string;
  code?: string;
  errors?: FieldErrors;
};

export class ApiError extends Error {
  readonly status: number | null;
  readonly code: string | null;
  readonly fieldErrors: FieldErrors;
  readonly problem: ProblemDetails | null;

  constructor(message: string, init: { status: number | null; problem: ProblemDetails | null }) {
    super(message);
    this.name = "ApiError";
    this.status = init.status;
    this.problem = init.problem;
    this.code = init.problem?.code ?? null;
    this.fieldErrors = init.problem?.errors ?? {};
  }

  /** Сеть недоступна или ответа нет. */
  get isNetworkError(): boolean {
    return this.status === null;
  }
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** Убирает префикс места параметра: `body.deadline_date` → `deadline_date`. */
const stripLocation = (field: string) => field.replace(/^(body|query|path)\./, "");

/**
 * Нормализует `errors` в словарь «поле → сообщения».
 * Формат backend: `[{field, message, code}]`, вложенные поля через точку
 * (`requirements.0.text`). Поддержан и словарь `{field: message | message[]}`.
 */
function normalizeErrors(raw: unknown): FieldErrors | undefined {
  const out: FieldErrors = {};
  if (Array.isArray(raw)) {
    for (const item of raw) {
      if (!isRecord(item)) continue;
      const message = typeof item.message === "string" ? item.message : typeof item.msg === "string" ? item.msg : null;
      if (!message) continue;
      const field = typeof item.field === "string" ? stripLocation(item.field) : "";
      (out[field] ??= []).push(message);
    }
  } else if (isRecord(raw)) {
    for (const [key, value] of Object.entries(raw)) {
      if (typeof value === "string") out[stripLocation(key)] = [value];
      else if (Array.isArray(value)) {
        out[stripLocation(key)] = value.filter((v): v is string => typeof v === "string");
      }
    }
  }
  return Object.keys(out).length ? out : undefined;
}

export function parseProblem(data: unknown): ProblemDetails | null {
  if (!isRecord(data)) return null;
  const pick = (key: string) => (typeof data[key] === "string" ? (data[key] as string) : undefined);
  const problem: ProblemDetails = {
    type: pick("type"),
    title: pick("title"),
    detail: pick("detail"),
    code: pick("code"),
    status: typeof data.status === "number" ? data.status : undefined,
    errors: normalizeErrors(data.errors),
  };
  const hasAny = Object.values(problem).some((v) => v !== undefined);
  return hasAny ? problem : null;
}

/** Любую ошибку запроса превращает в `ApiError`. Используется interceptor'ом клиента. */
export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  if (isAxiosError(error)) {
    const status = error.response?.status ?? null;
    const problem = parseProblem(error.response?.data);
    const message = problem?.detail ?? problem?.title ?? error.message;
    return new ApiError(message, { status, problem });
  }
  const message = error instanceof Error ? error.message : "Unknown error";
  return new ApiError(message, { status: null, problem: null });
}
