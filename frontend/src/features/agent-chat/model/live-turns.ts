import { toEvidenceList, type Evidence } from "@/entities/evidence";
import type { WsEvent } from "@/shared/ws";

import type { ChatHistory, ChatMessage, ChatStep } from "./types";

/**
 * Живой ход диалога: сообщение преподавателя, которое ещё не попало в историю,
 * и ответ агента, который собирается из событий канала `chat:{chat_id}`.
 *
 * История по REST — источник истины. Ход показывается, пока в истории нет ответа
 * ассистента с тем же `run_id`; после `run.finished` историю перечитывают, и ход исчезает.
 */
export type TurnPhase = "sending" | "send_failed" | "running" | "finished";
export type RunOutcome = "completed" | "partial" | "failed";

export type LiveTurn = {
  /** `client_message_id`, а для чужого запуска (другая вкладка, «Сгенерировать ещё») — `run:{run_id}`. */
  key: string;
  clientMessageId: string | null;
  runId: string | null;
  /** Текст преподавателя; `null` — запуск начат не из этого окна. */
  text: string | null;
  sentAt: number;
  /** Сообщения истории на момент отправки: по ним не ищем «своё» сообщение, если `run.started` потерялся. */
  seenMessageIds: readonly string[];
  lastActivityAt: number;
  phase: TurnPhase;
  /** Текст ответа из `message.delta` / `message.completed`. */
  reply: string;
  steps: ChatStep[];
  evidence: Evidence[];
  outcome: RunOutcome | null;
  partialReason: string | null;
  error: { code: string | null; message: string } | null;
};

export type LiveTurnsAction =
  | { type: "send"; clientMessageId: string; text: string; now: number; seenMessageIds?: readonly string[] }
  | { type: "accepted"; clientMessageId: string; now: number }
  | { type: "send_failed"; clientMessageId: string; message: string }
  | { type: "event"; event: WsEvent; now: number }
  | { type: "tick"; now: number }
  | { type: "prune"; history: ChatHistory };

/** Без событий дольше этого — считаем запуск потерянным и разблокируем ввод. */
export const STALE_TURN_MS = 180_000;

export const STALE_TURN_MESSAGE = "Агент долго не отвечает. Ответ появится в истории, когда будет готов.";

const RUN_EVENTS = new Set<string>([
  "run.started",
  "run.step",
  "message.delta",
  "message.completed",
  "run.failed",
  "run.finished",
]);

function str(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

function newTurn(partial: Partial<LiveTurn> & Pick<LiveTurn, "key" | "sentAt">): LiveTurn {
  return {
    clientMessageId: null,
    runId: null,
    text: null,
    seenMessageIds: [],
    lastActivityAt: partial.sentAt,
    phase: "running",
    reply: "",
    steps: [],
    evidence: [],
    outcome: null,
    partialReason: null,
    error: null,
    ...partial,
  };
}

/** Шаг «хода работы»: `finished`/`failed` заменяет последний `started` того же узла и инструмента. */
function mergeStep(steps: ChatStep[], step: ChatStep): ChatStep[] {
  if (step.status !== "started") {
    for (let i = steps.length - 1; i >= 0; i -= 1) {
      const prev = steps[i];
      if (prev.status === "started" && prev.node === step.node && prev.tool === step.tool) {
        const next = steps.slice();
        next[i] = { ...step, summary: step.summary ?? prev.summary };
        return next;
      }
    }
  }
  return [...steps, step];
}

function applyEvent(turn: LiveTurn, event: WsEvent, now: number): LiveTurn {
  const data = event.data;
  const next: LiveTurn = { ...turn, lastActivityAt: now, runId: turn.runId ?? str(data.run_id) };
  if (next.phase === "sending" || next.phase === "send_failed") next.phase = "running";
  switch (event.event) {
    case "run.step":
      next.steps = mergeStep(turn.steps, {
        node: str(data.node),
        tool: str(data.tool),
        status: str(data.status) ?? "started",
        summary: str(data.summary),
      });
      break;
    case "message.delta":
      next.reply = turn.reply + (typeof data.text === "string" ? data.text : "");
      break;
    case "message.completed":
      next.reply = typeof data.text === "string" ? data.text : turn.reply;
      next.evidence = Array.isArray(data.evidence) ? toEvidenceList(data.evidence) : turn.evidence;
      break;
    case "run.failed":
      next.error = {
        code: str(data.code),
        message: str(data.message) ?? "Агент не смог ответить",
      };
      break;
    case "run.finished": {
      const status = str(data.status);
      next.phase = "finished";
      next.outcome = status === "completed" || status === "partial" || status === "failed" ? status : "failed";
      next.partialReason = str(data.partial_reason);
      break;
    }
  }
  return next;
}

export function liveTurnsReducer(turns: LiveTurn[], action: LiveTurnsAction): LiveTurn[] {
  switch (action.type) {
    case "send": {
      const existing = turns.find((t) => t.clientMessageId === action.clientMessageId);
      if (existing) {
        // повтор после ошибки отправки: тот же client_message_id, запуск не дублируется
        return turns.map((t) =>
          t === existing ? { ...t, phase: "sending", error: null, lastActivityAt: action.now } : t,
        );
      }
      return [
        ...turns,
        newTurn({
          key: action.clientMessageId,
          clientMessageId: action.clientMessageId,
          text: action.text,
          sentAt: action.now,
          seenMessageIds: action.seenMessageIds ?? [],
          phase: "sending",
        }),
      ];
    }
    case "accepted":
      return turns.map((t) =>
        t.clientMessageId === action.clientMessageId && t.phase === "sending"
          ? { ...t, phase: "running", lastActivityAt: action.now }
          : t,
      );
    case "send_failed":
      return turns.map((t) =>
        t.clientMessageId === action.clientMessageId && t.phase === "sending"
          ? { ...t, phase: "send_failed", error: { code: null, message: action.message } }
          : t,
      );
    case "event": {
      const { event, now } = action;
      if (!RUN_EVENTS.has(event.event)) return turns;
      const cmid = str(event.data.client_message_id);
      const runId = str(event.data.run_id);
      const index = turns.findIndex(
        (t) => (cmid !== null && t.clientMessageId === cmid) || (runId !== null && t.runId === runId),
      );
      if (index >= 0) {
        const next = turns.slice();
        next[index] = applyEvent(turns[index], event, now);
        return next;
      }
      // запуск из другого окна или «Сгенерировать ещё»: показываем ход работы, пока он идёт
      if (event.event === "run.finished" || event.event === "run.failed") return turns;
      if (cmid === null && runId === null) return turns;
      const turn = newTurn({ key: cmid ?? `run:${runId}`, clientMessageId: cmid, sentAt: now });
      return [...turns, applyEvent(turn, event, now)];
    }
    case "tick": {
      let changed = false;
      const next = turns.map((t) => {
        if ((t.phase === "running" || t.phase === "sending") && action.now - t.lastActivityAt > STALE_TURN_MS) {
          changed = true;
          return {
            ...t,
            phase: "finished" as const,
            outcome: "failed" as const,
            error: { code: "timeout", message: STALE_TURN_MESSAGE },
          };
        }
        return t;
      });
      return changed ? next : turns;
    }
    case "prune": {
      const { covered } = indexHistory(action.history.items, turns);
      const next = turns.filter((t) => !covered.has(t.key));
      return next.length === turns.length ? turns : next;
    }
  }
}

/**
 * Сопоставляет ходы с историей.
 * - `runIds`: `run_id` хода; если `run.started` потерялся — по новому (не виденному при отправке)
 *   сообщению преподавателя с тем же текстом;
 * - `covered`: ходы, ответ на которые уже есть в истории (их больше не показываем);
 * - `teacherShown`: ходы, чьё сообщение преподавателя уже есть в истории.
 */
function indexHistory(items: readonly ChatMessage[], turns: readonly LiveTurn[]) {
  const assistantRuns = new Set<string>();
  const teacherByRun = new Map<string, ChatMessage>();
  for (const m of items) {
    if (!m.run_id) continue;
    if (m.role === "assistant") assistantRuns.add(m.run_id);
    else teacherByRun.set(m.run_id, m);
  }
  const claimed = new Set(turns.map((t) => t.runId).filter((id): id is string => id !== null));
  const runIds = new Map<string, string | null>();
  for (const turn of turns) {
    let runId = turn.runId;
    if (runId === null && turn.text !== null) {
      const text = turn.text.trim();
      const match = items.find(
        (m) =>
          m.role === "teacher" &&
          m.run_id &&
          !claimed.has(m.run_id) &&
          !turn.seenMessageIds.includes(m.id) &&
          m.text.trim() === text,
      );
      if (match?.run_id) {
        runId = match.run_id;
        claimed.add(runId);
      }
    }
    runIds.set(turn.key, runId);
  }
  const covered = new Set<string>();
  const teacherShown = new Set<string>();
  for (const turn of turns) {
    const runId = runIds.get(turn.key);
    if (!runId) continue;
    if (assistantRuns.has(runId)) covered.add(turn.key);
    if (teacherByRun.has(runId)) teacherShown.add(turn.key);
  }
  return { covered, teacherShown };
}

export type TimelineItem =
  | { kind: "message"; key: string; message: ChatMessage }
  | { kind: "turn"; key: string; turn: LiveTurn; showTeacher: boolean };

/** Лента чата: история, затем живые ходы, ответов на которые в истории ещё нет. */
export function buildTimeline(history: readonly ChatMessage[], turns: readonly LiveTurn[]): TimelineItem[] {
  const { covered, teacherShown } = indexHistory(history, turns);
  const items: TimelineItem[] = history.map((message) => ({ kind: "message", key: message.id, message }));
  for (const turn of turns) {
    if (covered.has(turn.key)) continue;
    items.push({ kind: "turn", key: turn.key, turn, showTeacher: turn.text !== null && !teacherShown.has(turn.key) });
  }
  return items;
}

/** Есть ли незавершённый ход: пока он идёт, ввод заблокирован и история опрашивается. */
export function hasActiveTurn(timeline: readonly TimelineItem[]): boolean {
  return timeline.some(
    (item) => item.kind === "turn" && (item.turn.phase === "sending" || item.turn.phase === "running"),
  );
}
