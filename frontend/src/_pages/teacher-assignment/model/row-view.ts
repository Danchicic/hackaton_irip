import type { ApiSchema } from "@/shared/api";
import type { BadgeVariant } from "@/shared/ui/badge";

export type SubmissionRow = ApiSchema<"AssignmentSubmissionRow">;

export type RequirementsCell =
  | { kind: "badge"; variant: BadgeVariant; label: string }
  | { kind: "text"; label: string };

/** «5 из 6» — оранжевый, «6 из 6» — зелёный; пока проверка идёт — «Проверяется». */
export function requirementsCell(row: SubmissionRow): RequirementsCell {
  const { requirements_passed: passed, requirements_total: total } = row;
  if (passed !== null && total !== null && total > 0) {
    return { kind: "badge", variant: passed >= total ? "success" : "warning", label: `${passed} из ${total}` };
  }
  if (row.attempt_status === "deploying" || row.review_status === "queued" || row.review_status === "running") {
    return { kind: "text", label: "Проверяется" };
  }
  if (row.attempt_status === "deploy_failed") return { kind: "text", label: "Не развёрнуто" };
  return { kind: "text", label: "—" };
}

/** Процент дубликата («12 %»); высокий уровень — красный бейдж. ИИ-генерация — `AiGenerationCell`. */
export function percentLabel(value: number | null): string {
  return value === null ? "—" : `${value} %`;
}
