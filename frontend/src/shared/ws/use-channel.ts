"use client";

import { useEffect, useEffectEvent } from "react";
import { useQueryClient, type QueryKey } from "@tanstack/react-query";

import type { WsChannel, WsEvent, WsEventName } from "./protocol";
import { wsClient } from "./ws-instance";

/** Живые потоки: несут данные, а не сигнал «перечитать», кэш по ним не инвалидируется. */
export const LIVE_EVENTS: ReadonlySet<WsEventName> = new Set<WsEventName>([
  "pipeline.log",
  "message.delta",
  "run.step",
]);

export type UseChannelOptions = {
  /** Какие запросы перечитать по событию и после переподключения сокета. */
  invalidate?: readonly QueryKey[];
  /** Фильтр событий для инвалидации. По умолчанию — все, кроме `LIVE_EVENTS`. */
  shouldInvalidate?: (event: WsEvent) => boolean;
  /** Обработчик каждого события (живой лог, дельты сообщения, тосты). */
  onEvent?: (event: WsEvent) => void;
  /** Выключить подписку (например, пока нет `chat_id`). */
  enabled?: boolean;
};

/**
 * Подписка компонента на канал WebSocket.
 *
 * ```tsx
 * useChannel(channels.submission(sid), {
 *   invalidate: [queryKeys.teacher.submission(sid)],
 * });
 * ```
 * Событие — сигнал перечитать данные: хук инвалидирует `invalidate`.
 * После переподключения сокета ключи инвалидируются тоже (события могли потеряться).
 */
export function useChannel(channel: WsChannel | null | undefined, options: UseChannelOptions = {}) {
  const queryClient = useQueryClient();
  const enabled = options.enabled ?? true;

  const invalidateAll = useEffectEvent(() => {
    for (const queryKey of options.invalidate ?? []) {
      void queryClient.invalidateQueries({ queryKey });
    }
  });

  const handleEvent = useEffectEvent((event: WsEvent) => {
    options.onEvent?.(event);
    const should = options.shouldInvalidate ?? ((e: WsEvent) => !LIVE_EVENTS.has(e.event));
    if (should(event)) invalidateAll();
  });

  useEffect(() => {
    if (!channel || !enabled) return;
    return wsClient.subscribe(channel, handleEvent, invalidateAll);
  }, [channel, enabled]);
}
