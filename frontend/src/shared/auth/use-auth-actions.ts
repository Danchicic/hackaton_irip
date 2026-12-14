"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { queryKeys, useSessionStore } from "@/shared/api";
import { wsClient } from "@/shared/ws";

import { fetchMe, loginRequest, logoutRequest, type LoginCredentials, type Me } from "./session-api";

/**
 * Вход: `POST /api/auth/login`, токен в память, затем `GET /api/me`.
 * Мутация возвращает профиль — страница решает, куда вести по роли.
 * Ошибки — `ApiError` (Problem Details), разложите их через `applyApiErrors`.
 */
export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (credentials: LoginCredentials): Promise<Me> => {
      const { access_token } = await loginRequest(credentials);
      useSessionStore.getState().setAccessToken(access_token);
      return queryClient.fetchQuery({ queryKey: queryKeys.me(), queryFn: ({ signal }) => fetchMe(signal) });
    },
  });
}

/**
 * Выход: `POST /api/auth/logout`, затем очистка токена, кэша запросов и WS-подписок.
 * Локальная сессия очищается, даже если запрос выхода не прошёл.
 */
export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      try {
        await logoutRequest();
      } finally {
        wsClient.reset();
        useSessionStore.getState().clearSession();
        queryClient.clear();
      }
    },
  });
}
