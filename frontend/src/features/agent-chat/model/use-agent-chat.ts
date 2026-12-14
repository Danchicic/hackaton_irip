"use client";

import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { getErrorMessage } from "@/shared/api";
import { createUuid } from "@/shared/lib/uuid";
import { channels, useChannel, type WsEvent } from "@/shared/ws";

import { buildTimeline, hasActiveTurn, liveTurnsReducer, type LiveTurn } from "./live-turns";
import type { AgentChatAdapter, ChatHistory, SandboxEventStatus } from "./types";

/** Пока ход идёт, история опрашивается: страховка от потерянных событий сокета. */
const ACTIVE_POLL_MS = 5_000;

export type DraftUpdatedEvent = {
  requirement_ids: string[];
  question_ids: string[];
  conflicts: unknown[];
};

export type UseAgentChatOptions = {
  adapter: AgentChatAdapter;
  /** Каждое событие канала `chat:{chat_id}` (`draft.updated`, `scenario.drafted`, …). */
  onEvent?: (event: WsEvent) => void;
  /** `draft.updated` — агент изменил требования или вопросы черновика (экран 3). */
  onDraftUpdated?: (data: DraftUpdatedEvent) => void;
  /** `run.finished` — ответ закончен, история уже перечитана. */
  onRunFinished?: (event: WsEvent) => void;
};

function toStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

/**
 * Состояние чата с агентом.
 *
 * Порядок по `docs/backend/prd.md`, раздел 6: история (`GET`) → `chat_id` → подписка на
 * `chat:{chat_id}` → отправка (`POST` с `client_message_id`). Ответ стримится `message.delta`,
 * шаги — `run.step`, конец — `run.finished`, после него история перечитывается по REST.
 */
export function useAgentChat({ adapter, onEvent, onDraftUpdated, onRunFinished }: UseAgentChatOptions) {
  const queryClient = useQueryClient();
  const [turns, dispatch] = useReducer(liveTurnsReducer, [] as LiveTurn[]);
  const [sandboxEvent, setSandboxEvent] = useState<SandboxEventStatus | null>(null);

  // последний адаптер: страница может пересоздавать его на каждый рендер (переключатели контекста)
  const adapterRef = useRef(adapter);
  useEffect(() => {
    adapterRef.current = adapter;
  });

  const { queryKey } = adapter;
  const history = useQuery({
    queryKey,
    queryFn: async ({ signal }) => {
      const data = await adapterRef.current.fetchHistory(signal);
      // убираем ходы, ответ на которые уже пришёл в истории
      dispatch({ type: "prune", history: data });
      return data;
    },
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      return hasActiveTurn(buildTimeline(items, turns)) ? ACTIVE_POLL_MS : false;
    },
  });

  const items = history.data?.items;
  const timeline = useMemo(() => buildTimeline(items ?? [], turns), [items, turns]);
  const busy = hasActiveTurn(timeline);
  const chatId = history.data?.chat_id ?? null;

  // потерянный запуск не должен блокировать ввод навсегда
  useEffect(() => {
    if (!busy) return;
    const id = setInterval(() => dispatch({ type: "tick", now: Date.now() }), ACTIVE_POLL_MS);
    return () => clearInterval(id);
  }, [busy]);

  // `useChannel` сам вызывает последнюю версию обработчика
  const handleEvent = (event: WsEvent) => {
    dispatch({ type: "event", event, now: Date.now() });
    const data = event.data;
    switch (event.event) {
      case "sandbox.status": {
        const status = data.status;
        if (status === "provisioning" || status === "deploying" || status === "ready" || status === "failed") {
          setSandboxEvent(status);
        }
        break;
      }
      case "draft.updated":
        onDraftUpdated?.({
          requirement_ids: toStringArray(data.requirement_ids),
          question_ids: toStringArray(data.question_ids),
          conflicts: Array.isArray(data.conflicts) ? data.conflicts : [],
        });
        break;
      case "run.started": {
        // запуск не из этого окна: сообщение преподавателя берём из истории
        const cmid = data.client_message_id;
        if (!turns.some((t) => t.clientMessageId !== null && t.clientMessageId === cmid)) {
          void queryClient.invalidateQueries({ queryKey });
        }
        break;
      }
      case "run.finished":
        void queryClient.refetchQueries({ queryKey }).then(() => onRunFinished?.(event));
        break;
    }
    onEvent?.(event);
  };

  useChannel(chatId ? channels.chat(chatId) : null, {
    // события чата — живой поток; историю перечитываем сами по `run.finished` и после переподключения
    invalidate: [queryKey],
    shouldInvalidate: () => false,
    onEvent: handleEvent,
  });

  const post = useCallback(
    async (clientMessageId: string, text: string) => {
      const seenMessageIds = (queryClient.getQueryData<ChatHistory>(queryKey)?.items ?? []).map((m) => m.id);
      dispatch({ type: "send", clientMessageId, text, now: Date.now(), seenMessageIds });
      try {
        const accepted = await adapterRef.current.send({ text, clientMessageId });
        dispatch({ type: "accepted", clientMessageId, now: Date.now() });
        if (chatId !== null && accepted.chat_id !== chatId) {
          // у попытки новый чат (пересдача): перечитываем историю и переподписываемся
          void queryClient.invalidateQueries({ queryKey });
        }
      } catch (error) {
        dispatch({ type: "send_failed", clientMessageId, message: getErrorMessage(error) });
      }
    },
    [chatId, queryClient, queryKey],
  );

  /** Отправить сообщение. Возвращает `false`, если отправка сейчас невозможна. */
  const send = useCallback(
    (raw: string): boolean => {
      const text = raw.trim();
      if (!text || busy || chatId === null) return false;
      void post(createUuid(), text);
      return true;
    },
    [busy, chatId, post],
  );

  /** Повторить отправку после ошибки с тем же `client_message_id` (запуск не дублируется). */
  const retry = useCallback(
    (key: string) => {
      const turn = turns.find((t) => t.key === key);
      if (!turn || turn.phase !== "send_failed" || turn.clientMessageId === null || turn.text === null) return;
      void post(turn.clientMessageId, turn.text);
    },
    [post, turns],
  );

  return { history, chatId, timeline, busy, send, retry, sandboxEvent };
}

export type AgentChatState = ReturnType<typeof useAgentChat>;
