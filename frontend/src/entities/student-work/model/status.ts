import type { ApiSchema } from "@/shared/api";
import type { BadgeVariant } from "@/shared/ui/badge";

export type StudentWorkStatus = ApiSchema<"StudentWorkStatus">;
export type PipelineRunStatus = ApiSchema<"PipelineRunStatus">;
export type SubmissionFormat = ApiSchema<"SubmissionFormat">;

type StatusLook = { label: string; tone: BadgeVariant };

/**
 * Что видит студент (`docs/backend/prd.md` 4.4) и тон бейджа по макету (С2, С3, С5):
 * «Не сдано» — оранжевый, «На проверке» / «Разворачивается» — синий,
 * «Не развёрнуто» — красный, «Проверено» — зелёный.
 */
export const WORK_STATUS: Record<StudentWorkStatus, StatusLook> = {
  not_submitted: { label: "Не сдано", tone: "warning" },
  deploying: { label: "Разворачивается", tone: "info" },
  deploy_failed: { label: "Не развёрнуто", tone: "danger" },
  reviewing: { label: "На проверке", tone: "info" },
  checked: { label: "Автопроверка завершена", tone: "info" },
  graded: { label: "Проверено", tone: "success" },
};

/** Колонка «Пайплайн» (С2): только для GitHub, `null` → «—». */
export const PIPELINE_STATUS: Record<PipelineRunStatus, StatusLook> = {
  queued: { label: "В очереди", tone: "neutral" },
  running: { label: "Выполняется", tone: "info" },
  succeeded: { label: "Успешно", tone: "success" },
  failed: { label: "Ошибка", tone: "danger" },
};

/** «Ссылка на GitHub» / «Файл» — строка «Формат» (С3). */
export const FORMAT_LABEL: Record<SubmissionFormat, string> = {
  github: "Ссылка на GitHub",
  archive: "ZIP-архив проекта",
  file: "Файл",
};

/** «сдача ссылкой на GitHub» / «сдача файлом» — подзаголовки С3, С4а. */
export const FORMAT_PHRASE: Record<SubmissionFormat, string> = {
  github: "сдача ссылкой на GitHub",
  archive: "сдача ZIP-архивом проекта",
  file: "сдача файлом",
};
