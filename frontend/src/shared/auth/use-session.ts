"use client";

import { useQuery } from "@tanstack/react-query";

import { queryKeys, refreshAccessToken, useSessionStore } from "@/shared/api";
import { DEFAULT_TIMEZONE } from "@/shared/config";

import { fetchMe } from "./session-api";

/** Статус сессии: `unknown` → (refresh) → `authenticated` | `anonymous`. */
export const useSessionStatus = () => useSessionStore((s) => s.status);

/**
 * Восстановление сессии при загрузке приложения: `POST /api/auth/refresh`.
 * Вызывается один раз в провайдерах `_app`. Ошибка сети/5xx — `error` и `retry`
 * (сессия не сбрасывается); 401 — статус `anonymous`.
 */
export function useSessionBootstrap() {
  const status = useSessionStatus();
  const query = useQuery({
    queryKey: queryKeys.sessionBootstrap(),
    queryFn: async () => {
      await refreshAccessToken();
      return true;
    },
    enabled: status === "unknown",
    retry: false,
    staleTime: Infinity,
    gcTime: Infinity,
    refetchOnWindowFocus: false,
  });
  return {
    status,
    error: query.error,
    isError: query.isError && status === "unknown",
    retry: () => void query.refetch(),
  };
}

/** Профиль текущего пользователя (`GET /api/me`). Запрашивается только при активной сессии. */
export function useMe() {
  const status = useSessionStatus();
  return useQuery({
    queryKey: queryKeys.me(),
    queryFn: ({ signal }) => fetchMe(signal),
    enabled: status === "authenticated",
    staleTime: 5 * 60_000,
  });
}

/** Часовой пояс для форматирования дат (`timezone` из `/api/me`). */
export function useTimeZone(): string {
  return useMe().data?.timezone ?? DEFAULT_TIMEZONE;
}
