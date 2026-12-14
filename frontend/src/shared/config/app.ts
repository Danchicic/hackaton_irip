/** Публичные настройки приложения. Секретов и адресов окружений здесь нет. */

/** Базовый путь API: один origin, Nginx проксирует `/api` в backend. */
export const API_BASE_URL = "/api";

/** WebSocket-эндпоинт backend (`docs/backend/prd.md`, раздел 6). */
export const WS_PATH = "/api/ws";

/** Часовой пояс по умолчанию, пока `/api/me` не загружен (`APP_TIMEZONE`). */
export const DEFAULT_TIMEZONE = "Europe/Moscow";

/** Название в шапке и на экране входа. */
export const APP_BRAND = "Кафедра";
