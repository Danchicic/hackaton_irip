import type { QueryKey } from "@tanstack/react-query";

import type { ApiSchema } from "@/shared/api";

/** История чата: `{chat_id, items}` (`docs/agents/prd.md`, раздел 8). */
export type ChatHistory = ApiSchema<"ChatHistory">;
export type ChatMessage = ApiSchema<"ChatMessage">;
export type ChatStep = ApiSchema<"ChatStep">;
export type ChatAccepted = ApiSchema<"ChatAccepted">;
export type RunStatus = ApiSchema<"RunStatus">;

/**
 * Источник данных чата. Виджет не знает эндпоинтов: страница передаёт адаптер
 * (готовые — `submissionChatAdapter`, `assignmentDraftChatAdapter`).
 * Адаптер можно пересоздавать на каждый рендер: виджет берёт последний,
 * а ключ кэша `queryKey` должен оставаться прежним для того же чата.
 */
export type AgentChatAdapter = {
  /** Ключ истории в кэше TanStack Query (из `queryKeys`). */
  queryKey: QueryKey;
  /** `GET …/chat/messages` → `{chat_id, items}`. */
  fetchHistory: (signal?: AbortSignal) => Promise<ChatHistory>;
  /** `POST …/chat/messages` → `202 {chat_id, client_message_id}`. */
  send: (message: { text: string; clientMessageId: string }) => Promise<ChatAccepted>;
};

/** Статус песочницы для строки под заголовком: из REST (`SandboxStatus`) или события `sandbox.status`. */
export type SandboxRestStatus = ApiSchema<"SandboxStatus">;
export type SandboxEventStatus = "provisioning" | "deploying" | "ready" | "failed";
