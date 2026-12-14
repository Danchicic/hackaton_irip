/**
 * Протокол WebSocket `/api/ws` (`docs/backend/prd.md`, раздел 6).
 * WS не описан в OpenAPI, поэтому сообщения типизированы здесь по PRD.
 * Меняется вместе с разделом 6 PRD.
 */

/** `submission:{id}`, `chat:{chat_id}`, `assignment:{id}`. */
export type WsChannel = `submission:${string}` | `chat:${string}` | `assignment:${string}`;

export const channels = {
  submission: (id: string): WsChannel => `submission:${id}`,
  chat: (chatId: string): WsChannel => `chat:${chatId}`,
  assignment: (id: string): WsChannel => `assignment:${id}`,
};

export type SubmissionEventName =
  | "submission.status_changed"
  | "pipeline.stage_started"
  | "pipeline.log"
  | "pipeline.stage_finished"
  | "pipeline.finished"
  | "review.status_changed"
  | "grade.updated"
  | "individual_questions.updated"
  | "feedback.updated";

export type ChatEventName =
  | "run.started"
  | "run.step"
  | "message.delta"
  | "message.completed"
  | "draft.updated"
  | "scenario.drafted"
  | "sandbox.status"
  | "run.finished"
  | "run.failed";

export type AssignmentEventName = "submission.updated";

export type WsEventName = SubmissionEventName | ChatEventName | AssignmentEventName;

/** Событие сервера. `data` — полезная нагрузка события, разбирайте её в месте использования. */
export type WsEvent = {
  type: "event";
  channel: WsChannel;
  event: WsEventName;
  data: Record<string, unknown>;
  ts: string;
};

export type WsServerError = { type: "error"; code: string; detail?: string };

export type WsServerMessage = WsEvent | WsServerError | { type: "pong" };

export type WsClientMessage =
  | { type: "auth"; token: string }
  | { type: "subscribe"; channel: WsChannel }
  | { type: "unsubscribe"; channel: WsChannel }
  | { type: "ping" };

export function parseServerMessage(raw: unknown): WsServerMessage | null {
  if (typeof raw !== "string") return null;
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null || !("type" in value)) return null;
  const message = value as { type: unknown };
  if (message.type === "event" || message.type === "error" || message.type === "pong") {
    return value as WsServerMessage;
  }
  return null;
}
