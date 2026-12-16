import { aiGenerationSummary } from "@/entities/ai-detection";
import type { ApiSchema } from "@/shared/api";

export type TeacherSubmission = ApiSchema<"TeacherSubmission">;
export type RequirementCheck = ApiSchema<"RequirementCheck">;

export type MetricTone = "success" | "warning" | "danger" | "neutral";

export type MetricView = {
  label: string;
  value: string;
  /** «из 6» рядом со значением. */
  suffix?: string;
  caption: string;
  tone: MetricTone;
};

const SIMILARITY: Record<ApiSchema<"SimilarityLevel">, { caption: string; tone: MetricTone }> = {
  low: { caption: "Низкий", tone: "success" },
  moderate: { caption: "Умеренный", tone: "warning" },
  high: { caption: "Высокий", tone: "danger" },
};

export function similarityMetric(metrics: TeacherSubmission["metrics"]): MetricView {
  const { similarity_percent: percent, similarity_level: level } = metrics;
  if (percent === null) return { label: "Дубликат", value: "—", caption: "Ещё не рассчитан", tone: "neutral" };
  const view = level ? SIMILARITY[level] : { caption: "", tone: "neutral" as const };
  return { label: "Дубликат", value: `${percent} %`, ...view };
}

/**
 * Вероятность ИИ-генерации: процент или состояние расчёта. Порогов нет, поэтому тон всегда нейтральный
 * (в макете «Умеренная» — отличие в `docs/design/README.md`). Подробности — блок `AiDetectionCard`.
 */
export function aiGenerationMetric(metrics: TeacherSubmission["metrics"]): MetricView {
  const { value, caption } = aiGenerationSummary(metrics.ai_generation_status, metrics.ai_generation_percent);
  return { label: "Вероятность ИИ-генерации", value, caption, tone: "neutral" };
}

function failedCaption(count: number): string {
  return count === 1 ? "Одно не пройдено" : `Не пройдено: ${count}`;
}

export function requirementsMetric(submission: TeacherSubmission): MetricView {
  const { requirements_passed: passed, requirements_total: total } = submission.metrics;
  if (passed === null || total === null) {
    return { label: "Требования", value: "—", caption: "Проверка не завершена", tone: "neutral" };
  }
  const failed = submission.requirements.filter((r) => r.status === "failed").length;
  const notChecked = submission.requirements.filter((r) => r.status === "not_checked").length;
  const base = { label: "Требования", value: String(passed), suffix: `из ${total}` };
  if (failed > 0) return { ...base, caption: failedCaption(failed), tone: "danger" };
  if (notChecked > 0) return { ...base, caption: `Не проверено: ${notChecked}`, tone: "warning" };
  if (passed < total) return { ...base, caption: failedCaption(total - passed), tone: "danger" };
  return { ...base, caption: "Все пройдены", tone: "success" };
}

/** Ссылка на репозиторий без протокола: «github.com/d-alekseev/notes-api». */
export function repoLabel(url: string): string {
  return url.replace(/^https?:\/\//, "").replace(/\/$/, "").replace(/\.git$/, "");
}
