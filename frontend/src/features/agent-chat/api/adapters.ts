import { apiGet, apiPost, queryKeys } from "@/shared/api";

import type { AgentChatAdapter } from "../model/types";

/** Чат с AssistantAgent по текущей попытке студента (экран 7, `docs/backend/prd.md` 5.5). */
export function submissionChatAdapter(submissionId: string): AgentChatAdapter {
  return {
    queryKey: queryKeys.teacher.submissionChat(submissionId),
    fetchHistory: (signal) =>
      apiGet("/api/teacher/submissions/{submission_id}/chat/messages", {
        path: { submission_id: submissionId },
        signal,
      }),
    send: ({ text, clientMessageId }) =>
      apiPost("/api/teacher/submissions/{submission_id}/chat/messages", {
        path: { submission_id: submissionId },
        body: { text, client_message_id: clientMessageId },
      }),
  };
}

/** Контекст запроса к AssignmentAgent: переключатели «Методичка» и «Память» (экран 3). */
export type AssignmentChatContext = {
  useMethodology: boolean;
  useMemory: boolean;
};

/**
 * Чат с AssignmentAgent по черновику задания (экраны 3 и 6а, `docs/backend/prd.md` 5.3).
 * Требования и вопросы агент меняет событием `draft.updated` — его обрабатывает страница
 * через `onEvent`/`onDraftUpdated` виджета.
 */
export function assignmentDraftChatAdapter(
  assignmentId: string,
  context: AssignmentChatContext = { useMethodology: true, useMemory: true },
): AgentChatAdapter {
  return {
    queryKey: queryKeys.teacher.assignmentDraftChat(assignmentId),
    fetchHistory: (signal) =>
      apiGet("/api/teacher/assignments/{assignment_id}/draft/chat/messages", {
        path: { assignment_id: assignmentId },
        signal,
      }),
    send: ({ text, clientMessageId }) =>
      apiPost("/api/teacher/assignments/{assignment_id}/draft/chat/messages", {
        path: { assignment_id: assignmentId },
        body: {
          text,
          client_message_id: clientMessageId,
          use_methodology: context.useMethodology,
          use_memory: context.useMemory,
        },
      }),
  };
}
