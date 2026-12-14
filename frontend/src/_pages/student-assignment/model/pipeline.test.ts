import { applyLiveLogEvent, defaultOpenStage, pipelineSummary, stageMeta, type Pipeline } from "./pipeline";

const stage = (code: "clone" | "build" | "up", position: number, status: Pipeline["stages"][number]["status"], duration_ms: number | null = null) => ({
  code,
  position,
  status,
  duration_ms,
  log_tail: null,
  error_excerpt: null,
});

const pipeline = (status: Pipeline["status"], stages: Pipeline["stages"]): Pipeline => ({
  id: "p1",
  number: 1,
  status,
  started_at: null,
  finished_at: null,
  can_rerun: status === "failed",
  stages,
});

describe("pipeline model", () => {
  it("describes a failed run like the mockup", () => {
    const p = pipeline("failed", [stage("clone", 1, "ok", 4000), stage("build", 2, "ok", 72000), stage("up", 3, "failed", 18000)]);
    expect(pipelineSummary(p)).toEqual({
      text: "Не развёрнуто: упал этап «Запуск сервисов на ВМ» · пройдено 2 из 3",
      tone: "danger",
    });
    expect(defaultOpenStage(p)).toBe("up");
    expect(stageMeta(p.stages[2])).toBe("Упал · 18 с");
  });

  it("describes a successful run with the total duration", () => {
    const p = pipeline("succeeded", [stage("clone", 1, "ok", 4000), stage("build", 2, "ok", 72000), stage("up", 3, "ok", 18000)]);
    expect(pipelineSummary(p).text).toBe("Решение развёрнуто на ВМ · 3 из 3 этапов · 1 мин 34 с");
    expect(defaultOpenStage(p)).toBeNull();
  });

  it("describes a running run by the current stage", () => {
    const p = pipeline("running", [stage("clone", 1, "ok", 4000), stage("build", 2, "running"), stage("up", 3, "waiting")]);
    expect(pipelineSummary(p)).toEqual({ text: "Идёт сборка · этап 2 из 3", tone: "info" });
    expect(stageMeta(p.stages[1])).toBe("Выполняется…");
    expect(stageMeta(p.stages[2])).toBe("Ожидает");
  });

  it("collects live log lines and restarts a stage on stage_started", () => {
    let log = applyLiveLogEvent({}, "pipeline.log", { stage: "build", lines: ["a", "b"] });
    log = applyLiveLogEvent(log, "pipeline.log", { stage: "build", lines: ["c"] });
    expect(log.build).toEqual(["a", "b", "c"]);
    log = applyLiveLogEvent(log, "pipeline.stage_started", { stage: "build" });
    expect(log.build).toEqual([]);
    expect(applyLiveLogEvent(log, "pipeline.log", { stage: "unknown", lines: ["x"] })).toBe(log);
  });
});
