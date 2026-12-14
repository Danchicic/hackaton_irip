import { ApiError } from "./problem-details";

/**
 * Понятные тексты по машинному `code` Problem Details.
 * Коды берите из `docs/backend/prd.md` / OpenAPI; добавляйте сюда по мере реализации экранов.
 * Неизвестный код — общий текст по HTTP-статусу.
 */
const MESSAGES_BY_CODE: Record<string, string> = {
  // коды backend: domain/common/errors.py, application/identity/auth.py
  "auth.unauthorized": "Сессия истекла, войдите снова",
  "auth.invalid_credentials": "Неверный логин или пароль",
  "auth.token.missing": "Сессия истекла, войдите снова",
  "auth.refresh.missing": "Сессия истекла, войдите снова",
  "auth.refresh.invalid": "Сессия истекла, войдите снова",
  "auth.refresh.reused": "Сессия завершена из соображений безопасности, войдите снова",
  "auth.refresh.expired": "Сессия истекла, войдите снова",
  "access.denied": "Недостаточно прав для этого действия",
  not_found: "Не найдено",
  conflict: "Данные изменились, обновите страницу",
  "validation.failed": "Проверьте правильность заполнения полей",
  "file.too_large": "Файл слишком большой",
  "file.unsupported_type": "Этот тип файла не поддерживается",
  gone: "Данные больше недоступны",
  not_ready: "Данные ещё готовятся, попробуйте чуть позже",
  "external.unavailable": "Сервис временно недоступен, попробуйте позже",
};

const MESSAGES_BY_STATUS: Record<number, string> = {
  400: "Запрос не выполнен: проверьте введённые данные",
  401: "Сессия истекла, войдите снова",
  403: "Недостаточно прав для этого действия",
  404: "Не найдено",
  409: "Данные изменились, обновите страницу",
  413: "Файл слишком большой",
  422: "Проверьте правильность заполнения полей",
  429: "Слишком много попыток, подождите немного",
};

const NETWORK_MESSAGE = "Нет связи с сервером. Проверьте подключение и повторите";
const FALLBACK_MESSAGE = "Что-то пошло не так. Повторите попытку позже";

/** Текст ошибки для пользователя. `overrides` — тексты конкретного экрана по `code`. */
export function getErrorMessage(error: unknown, overrides?: Record<string, string>): string {
  if (!(error instanceof ApiError)) return FALLBACK_MESSAGE;
  if (error.isNetworkError) return NETWORK_MESSAGE;
  if (error.code) {
    const text = overrides?.[error.code] ?? MESSAGES_BY_CODE[error.code];
    if (text) return text;
  }
  if (error.status !== null && error.status >= 500) return FALLBACK_MESSAGE;
  if (error.status !== null && MESSAGES_BY_STATUS[error.status]) {
    return MESSAGES_BY_STATUS[error.status];
  }
  return error.problem?.detail ?? FALLBACK_MESSAGE;
}
