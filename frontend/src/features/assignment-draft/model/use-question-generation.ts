"use client";

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { apiPost, getErrorMessage, queryKeys } from "@/shared/api";
import { createUuid } from "@/shared/lib/uuid";
import { channels, useChannel, type WsEvent } from "@/shared/ws";

import { draftChatQuery, type QuestionKind } from "../api/draft-api";
import { DRAFT_ERROR_MESSAGES } from "./basics-schema";

/** Если `run.finished` потерялся, ожидание снимается само и черновик перечитывается. */
const PENDING_TIMEOUT_MS = 3 * 60_000;

type Pending = { kind: QuestionKind; clientMessageId: string };

/**
 * «Сгенерировать ещё» (шаг «Вопросы» мастера и экран 6а):
 * `chat_id` → подписка на `chat:{chat_id}` → `POST …/draft/questions/generate`.
 * Новые вопросы backend сам пишет в черновик и шлёт `draft.updated` —
 * по нему перечитывается черновик. Генерация закончена по `run.finished`.
 */
export function useQuestionGeneration(assignmentId: string, knownChatId: string | null | undefined) {
  const queryClient = useQueryClient();
  const [pending, setPending] = useState<Pending | null>(null);
  const draftKey = queryKeys.teacher.assignmentDraft(assignmentId);

  const chat = useQuery({ ...draftChatQuery(assignmentId), enabled: !knownChatId });
  const chatId = knownChatId ?? chat.data?.chat_id ?? null;

  useChannel(chatId ? channels.chat(chatId) : null, {
    invalidate: [draftKey],
    shouldInvalidate: (e) => e.event === "draft.updated" || e.event === "run.finished",
    onEvent: (event: WsEvent) => {
      if (!pending || event.data.client_message_id !== pending.clientMessageId) return;
      if (event.event === "run.failed") {
        const message = typeof event.data.message === "string" ? event.data.message : null;
        toast.error(message ? `Не удалось сгенерировать вопросы: ${message}` : "Не удалось сгенерировать вопросы");
      }
      if (event.event === "run.finished") setPending(null);
    },
  });

  useEffect(() => {
    if (!pending) return;
    const timer = setTimeout(() => {
      setPending(null);
      void queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignmentDraft(assignmentId), exact: true });
    }, PENDING_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [pending, queryClient, assignmentId]);

  const start = useMutation({
    mutationFn: ({ kind, clientMessageId }: Pending) =>
      apiPost("/api/teacher/assignments/{assignment_id}/draft/questions/generate", {
        path: { assignment_id: assignmentId },
        body: { kind, count: 3, client_message_id: clientMessageId },
      }),
    onMutate: (vars) => setPending(vars),
    onError: (error) => {
      setPending(null);
      toast.error(getErrorMessage(error, DRAFT_ERROR_MESSAGES));
    },
  });

  return {
    /** Готово к запуску: `chat_id` известен и подписка оформлена. */
    ready: Boolean(chatId),
    pendingKind: pending?.kind ?? null,
    generate: (kind: QuestionKind) => {
      if (!chatId || pending) return;
      start.mutate({ kind, clientMessageId: createUuid() });
    },
  };
}
