import axios, { type AxiosError, type InternalAxiosRequestConfig } from "axios";

import { API_BASE_URL } from "@/shared/config";

import { ApiError, toApiError } from "./problem-details";
import { useSessionStore } from "./session-store";

declare module "axios" {
  interface AxiosRequestConfig {
    /** Не пытаться обновить токен на 401 (вход, refresh, выход). */
    skipAuthRefresh?: boolean;
    /** Внутренний флаг: запрос уже повторён после refresh. */
    _retried?: boolean;
  }
}

/**
 * Общий HTTP-клиент. Все запросы к backend идут только через него
 * (обычно через типизированные `apiGet/apiPost/...` из `./request`).
 * - baseURL относительный `/api`: один origin, без CORS;
 * - добавляет `Authorization: Bearer <access>` из памяти;
 * - на 401 один раз делает общий refresh и повторяет запрос;
 * - любые ошибки отклоняются как `ApiError` (Problem Details).
 */
export const http = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  headers: { Accept: "application/json" },
  timeout: 30_000,
});

/**
 * Пока сессия не восстановлена (`status: "unknown"`), запрос сначала ждёт общий refresh
 * (тот же, что запускает bootstrap). Страницы кабинета рендерятся сразу — layout не прячет
 * сегменты от Next, — и их запросы уходят уже с токеном, без лишних 401.
 * Вход, refresh и выход (`skipAuthRefresh`) не ждут. Ошибка refresh здесь не мешает запросу:
 * её покажет bootstrap, а запрос обработает обычный путь 401.
 */
http.interceptors.request.use(async (config) => {
  if (!config.skipAuthRefresh && useSessionStore.getState().status === "unknown") {
    await refreshAccessToken().catch(() => null);
  }
  const token = useSessionStore.getState().accessToken;
  if (token && !config.headers.has("Authorization")) {
    config.headers.set("Authorization", `Bearer ${token}`);
  }
  return config;
});

let refreshInFlight: Promise<string | null> | null = null;

function readAccessToken(data: unknown): string | null {
  if (typeof data === "object" && data !== null && "access_token" in data) {
    const token = (data as { access_token: unknown }).access_token;
    return typeof token === "string" && token ? token : null;
  }
  return null;
}

/**
 * Обновляет access-токен по refresh-cookie (`POST /api/auth/refresh`).
 * Параллельные вызовы ждут один общий запрос.
 * Возвращает новый токен или `null`, если сессии нет (401/403: нужен вход).
 * Сетевые и 5xx ошибки пробрасываются как `ApiError`: сессия при этом не сбрасывается.
 */
export function refreshAccessToken(): Promise<string | null> {
  refreshInFlight ??= http
    .post<unknown>("/auth/refresh", undefined, { skipAuthRefresh: true })
    .then((response) => {
      const token = readAccessToken(response.data);
      if (!token) throw new ApiError("Refresh response has no access_token", { status: response.status, problem: null });
      useSessionStore.getState().setAccessToken(token);
      return token;
    })
    .catch((error: unknown) => {
      const apiError = toApiError(error);
      if (apiError.status === 401 || apiError.status === 403) {
        useSessionStore.getState().clearSession();
        return null;
      }
      throw apiError;
    })
    .finally(() => {
      refreshInFlight = null;
    });
  return refreshInFlight;
}

http.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as InternalAxiosRequestConfig | undefined;
    if (error.response?.status === 401 && config && !config.skipAuthRefresh && !config._retried) {
      config._retried = true;
      // Токен уже обновил параллельный запрос — просто повторяем с новым.
      const current = useSessionStore.getState().accessToken;
      const sent = config.headers.get("Authorization");
      const token =
        current && sent !== `Bearer ${current}` ? current : await refreshAccessToken();
      if (token) {
        config.headers.set("Authorization", `Bearer ${token}`);
        return http.request(config);
      }
    }
    throw toApiError(error);
  },
);
