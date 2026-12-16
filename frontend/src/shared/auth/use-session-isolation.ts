"use client";

import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { subscribeToUserChange, useSessionStore } from "@/shared/api";

/** Канал между вкладками одного браузера: вход и выход в одной вкладке видны остальным. */
const SESSION_CHANNEL = "skillproof-session";

/**
 * Закрытые данные одного пользователя не видны следующему.
 *
 * - Смена пользователя или конец сессии (выход, истёкший refresh, вход другим пользователем в соседней
 *   вкладке) очищает кэш запросов: экраны перечитают данные уже с правами нового пользователя.
 * - Вход или выход в другой вкладке меняет refresh-cookie, общую для всех вкладок. Остальные вкладки узнают
 *   об этом через `BroadcastChannel` и перезагружаются: экраны прежнего пользователя не остаются открытыми
 *   до истечения его access-токена.
 * - Страница из back-forward cache браузера (кнопка «Назад» после полного перехода) хранит снимок DOM и
 *   память прежней сессии. Перед уходом в кэш она скрывается, а при возврате перезагружается: сессию
 *   заново восстанавливает refresh-cookie, права проверяет backend.
 */
export function useSessionIsolation() {
  const queryClient = useQueryClient();

  useEffect(() => subscribeToUserChange(() => queryClient.clear()), [queryClient]);

  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const channel = new BroadcastChannel(SESSION_CHANNEL);
    const unsubscribe = useSessionStore.subscribe((state, prev) => {
      if (state.subject !== prev.subject) channel.postMessage({ subject: state.subject });
    });
    channel.onmessage = (event: MessageEvent<{ subject?: string | null }>) => {
      const own = useSessionStore.getState();
      // вкладка ещё восстанавливает сессию: она и так прочитает актуальную cookie
      if (own.status === "unknown") return;
      if ((event.data?.subject ?? null) === own.subject) return;
      queryClient.clear();
      window.location.reload();
    };
    return () => {
      unsubscribe();
      channel.close();
    };
  }, [queryClient]);

  useEffect(() => {
    const onPageHide = (event: PageTransitionEvent) => {
      if (event.persisted) document.documentElement.style.visibility = "hidden";
    };
    const onPageShow = (event: PageTransitionEvent) => {
      if (!event.persisted) return;
      queryClient.clear();
      window.location.reload();
    };
    window.addEventListener("pagehide", onPageHide);
    window.addEventListener("pageshow", onPageShow);
    return () => {
      window.removeEventListener("pagehide", onPageHide);
      window.removeEventListener("pageshow", onPageShow);
    };
  }, [queryClient]);
}
