import type { ApiSchema } from "@/shared/api";
import { formatDuration } from "@/shared/lib/date";

export type Pipeline = ApiSchema<"Pipeline">;
export type PipelineStage = ApiSchema<"PipelineStage">;
export type StageCode = ApiSchema<"StageCode">;
export type StageStatus = ApiSchema<"StageStatus">;

/** Названия этапов (`docs/backend/prd.md` 7.2, экран С5). */
export const STAGE_NAME: Record<StageCode, string> = {
  clone: "Клонирование репозитория",
  build: "Сборка образа",
  up: "Запуск сервисов на ВМ",
};

/** У каких этапов есть лог, который можно раскрыть. */
export const STAGE_HAS_LOG: Record<StageStatus, boolean> = {
  ok: true,
  failed: true,
  running: true,
  waiting: false,
  skipped: false,
};

/** Подпись справа в строке этапа: «4 с», «Упал · 18 с», «Выполняется…», «Ожидает», «Пропущен». */
export function stageMeta(stage: PipelineStage): string {
  const duration = stage.duration_ms === null ? "" : formatDuration(stage.duration_ms);
  switch (stage.status) {
    case "ok":
      return duration;
    case "failed":
      return duration ? `Упал · ${duration}` : "Упал";
    case "running":
      return "Выполняется…";
    case "waiting":
      return "Ожидает";
    case "skipped":
      return "Пропущен";
  }
}

export type PipelineSummary = { text: string; tone: "danger" | "success" | "info" };

/** Строка под заголовком «Сборка и развёртывание на ВМ». */
export function pipelineSummary(pipeline: Pipeline): PipelineSummary {
  const stages = [...pipeline.stages].sort((a, b) => a.position - b.position);
  const total = stages.length;
  const passed = stages.filter((s) => s.status === "ok").length;

  if (pipeline.status === "failed") {
    const failed = stages.find((s) => s.status === "failed");
    const text = failed
      ? `Не развёрнуто: упал этап «${STAGE_NAME[failed.code]}» · пройдено ${passed} из ${total}`
      : `Не развёрнуто · пройдено ${passed} из ${total}`;
    return { text, tone: "danger" };
  }
  if (pipeline.status === "succeeded") {
    const ms = stages.reduce((sum, s) => sum + (s.duration_ms ?? 0), 0);
    const duration = ms > 0 ? ` · ${formatDuration(ms)}` : "";
    return { text: `Решение развёрнуто на ВМ · ${passed} из ${total} этапов${duration}`, tone: "success" };
  }
  if (pipeline.status === "queued") {
    return { text: `Сборка ожидает запуска · этап 1 из ${total}`, tone: "info" };
  }
  const current = stages.find((s) => s.status === "running") ?? stages.find((s) => s.status === "waiting");
  const index = current ? stages.indexOf(current) + 1 : passed;
  return { text: `Идёт сборка · этап ${index} из ${total}`, tone: "info" };
}

/** Какой этап раскрыт по умолчанию: упавший (как в макете). */
export function defaultOpenStage(pipeline: Pipeline): StageCode | null {
  return pipeline.status === "failed" ? (pipeline.stages.find((s) => s.status === "failed")?.code ?? null) : null;
}

/** Живой вывод этапов из `pipeline.log`: строки по коду этапа. */
export type LiveLog = Partial<Record<StageCode, string[]>>;

const STAGE_CODES: readonly string[] = ["clone", "build", "up"];

const isStageCode = (value: unknown): value is StageCode => typeof value === "string" && STAGE_CODES.includes(value);

/**
 * Применяет событие канала `submission:{id}` к живому логу:
 * `pipeline.stage_started` начинает вывод этапа заново (в том числе после «Запустить заново»),
 * `pipeline.log` (`{stage, lines}`) дописывает строки.
 */
export function applyLiveLogEvent(log: LiveLog, event: string, data: Record<string, unknown>): LiveLog {
  const stage = data.stage;
  if (!isStageCode(stage)) return log;
  if (event === "pipeline.stage_started") return { ...log, [stage]: [] };
  if (event === "pipeline.log") {
    const lines = Array.isArray(data.lines) ? data.lines.filter((l): l is string => typeof l === "string") : [];
    if (lines.length === 0) return log;
    return { ...log, [stage]: [...(log[stage] ?? []), ...lines] };
  }
  return log;
}
