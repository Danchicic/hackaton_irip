import type { WsEvent } from "@/shared/ws";

import { buildTimeline, hasActiveTurn, liveTurnsReducer, STALE_TURN_MS, type LiveTurn } from "./live-turns";
import type { ChatMessage } from "./types";

const CHAT = "chat:c1" as const;

function ev(event: WsEvent["event"], data: Record<string, unknown>): WsEvent {
  return { type: "event", channel: CHAT, event, data, ts: "2026-12-09T18:14:00Z" };
}

function run(actions: Parameters<typeof liveTurnsReducer>[1][]): LiveTurn[] {
  return actions.reduce(liveTurnsReducer, [] as LiveTurn[]);
}

const msg = (partial: Partial<ChatMessage> & Pick<ChatMessage, "id" | "role">): ChatMessage => ({
  text: "",
  created_at: "2026-12-09T18:14:00Z",
  run_id: null,
  run_status: null,
  steps: [],
  evidence: [],
  draft: null,
  ...partial,
});

const base = { client_message_id: "m1", run_id: "r1" };

describe("liveTurnsReducer", () => {
  it("collects a streamed answer, steps and evidence until run.finished", () => {
    const turns = run([
      { type: "send", clientMessageId: "m1", text: "Запусти тесты", now: 0 },
      { type: "accepted", clientMessageId: "m1", now: 1 },
      { type: "event", event: ev("run.started", base), now: 2 },
      { type: "event", event: ev("run.step", { ...base, node: "act", tool: "run_tests", status: "started", summary: "Запускаю pytest" }), now: 3 },
      { type: "event", event: ev("message.delta", { ...base, text: "Запустил pytest: " }), now: 4 },
      { type: "event", event: ev("run.step", { ...base, node: "act", tool: "run_tests", status: "finished", summary: null }), now: 5 },
      { type: "event", event: ev("message.delta", { ...base, text: "14 тестов." }), now: 6 },
      {
        type: "event",
        event: ev("message.completed", {
          ...base,
          message_id: "a1",
          text: "Запустил pytest: 14 тестов, все прошли.",
          evidence: [{ id: "e1", kind: "test", ref: "pytest", excerpt: "14 passed" }],
        }),
        now: 7,
      },
      { type: "event", event: ev("run.finished", { ...base, status: "completed", partial_reason: null }), now: 8 },
    ]);
    expect(turns).toHaveLength(1);
    const [turn] = turns;
    expect(turn.runId).toBe("r1");
    expect(turn.phase).toBe("finished");
    expect(turn.outcome).toBe("completed");
    expect(turn.reply).toBe("Запустил pytest: 14 тестов, все прошли.");
    expect(turn.steps).toEqual([{ node: "act", tool: "run_tests", status: "finished", summary: "Запускаю pytest" }]);
    expect(turn.evidence.map((e) => e.id)).toEqual(["e1"]);
  });

  it("keeps a failed send for retry with the same client_message_id", () => {
    let turns = run([
      { type: "send", clientMessageId: "m1", text: "Привет", now: 0 },
      { type: "send_failed", clientMessageId: "m1", message: "Сервис недоступен" },
    ]);
    expect(turns[0].phase).toBe("send_failed");
    turns = liveTurnsReducer(turns, { type: "send", clientMessageId: "m1", text: "Привет", now: 5 });
    expect(turns).toHaveLength(1);
    expect(turns[0].phase).toBe("sending");
    expect(turns[0].error).toBeNull();
  });

  it("records run.failed and finishes", () => {
    const turns = run([
      { type: "send", clientMessageId: "m1", text: "x", now: 0 },
      { type: "event", event: ev("run.failed", { ...base, code: "agent_timeout", message: "Агент не ответил" }), now: 1 },
      { type: "event", event: ev("run.finished", { ...base, status: "failed", partial_reason: null }), now: 2 },
    ]);
    expect(turns[0].error).toEqual({ code: "agent_timeout", message: "Агент не ответил" });
    expect(turns[0].outcome).toBe("failed");
  });

  it("shows runs started elsewhere and ignores unrelated events", () => {
    const turns = run([
      { type: "event", event: ev("draft.updated", { ...base, requirement_ids: [] }), now: 0 },
      { type: "event", event: ev("run.finished", { client_message_id: "zz", run_id: "r9", status: "completed" }), now: 0 },
      { type: "event", event: ev("run.step", { client_message_id: null, run_id: "r2", node: "plan", status: "started" }), now: 1 },
    ]);
    expect(turns).toHaveLength(1);
    expect(turns[0]).toMatchObject({ key: "run:r2", text: null, runId: "r2", phase: "running" });
  });

  it("unblocks a stale run", () => {
    const turns = run([
      { type: "send", clientMessageId: "m1", text: "x", now: 0 },
      { type: "accepted", clientMessageId: "m1", now: 0 },
      { type: "tick", now: STALE_TURN_MS + 1 },
    ]);
    expect(turns[0].phase).toBe("finished");
    expect(turns[0].error?.code).toBe("timeout");
  });

  it("prunes turns answered in history", () => {
    const turns = run([
      { type: "send", clientMessageId: "m1", text: "x", now: 0 },
      { type: "event", event: ev("run.started", base), now: 1 },
    ]);
    const pruned = liveTurnsReducer(turns, {
      type: "prune",
      history: { chat_id: "c1", items: [msg({ id: "a1", role: "assistant", run_id: "r1", text: "ok" })] },
    });
    expect(pruned).toEqual([]);
  });
});

describe("buildTimeline", () => {
  it("does not mistake an earlier message with the same text for the new one", () => {
    const old = [
      msg({ id: "t0", role: "teacher", run_id: "r0", text: "Запусти тесты" }),
      msg({ id: "a0", role: "assistant", run_id: "r0", text: "Готово" }),
    ];
    const turns = run([
      { type: "send", clientMessageId: "m1", text: "Запусти тесты", now: 0, seenMessageIds: ["t0", "a0"] },
      { type: "accepted", clientMessageId: "m1", now: 1 },
    ]);
    const timeline = buildTimeline(old, turns);
    expect(timeline.at(-1)).toMatchObject({ kind: "turn", showTeacher: true });
    expect(hasActiveTurn(timeline)).toBe(true);
  });

  const sentAt = Date.parse("2026-12-09T18:14:00Z");

  it("hides the local teacher bubble once history has it and keeps the live answer", () => {
    const turns = run([
      { type: "send", clientMessageId: "m1", text: "Запусти тесты", now: sentAt },
      { type: "event", event: ev("run.started", base), now: sentAt + 1 },
    ]);
    const history = [msg({ id: "t1", role: "teacher", run_id: "r1", text: "Запусти тесты" })];
    const timeline = buildTimeline(history, turns);
    expect(timeline.map((i) => i.kind)).toEqual(["message", "turn"]);
    expect(timeline[1]).toMatchObject({ kind: "turn", showTeacher: false });
    expect(hasActiveTurn(timeline)).toBe(true);
  });

  it("matches a turn by text when run.started was lost", () => {
    const turns = run([
      { type: "send", clientMessageId: "m1", text: "Запусти тесты", now: sentAt },
      { type: "accepted", clientMessageId: "m1", now: sentAt },
    ]);
    const history = [
      msg({ id: "t1", role: "teacher", run_id: "r1", text: "Запусти тесты" }),
      msg({ id: "a1", role: "assistant", run_id: "r1", text: "Готово" }),
    ];
    const timeline = buildTimeline(history, turns);
    expect(timeline.map((i) => i.key)).toEqual(["t1", "a1"]);
    expect(hasActiveTurn(timeline)).toBe(false);
  });
});
