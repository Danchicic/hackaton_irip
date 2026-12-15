import { z } from "zod";

import type { ApiSchema } from "@/shared/api";

type SubmissionFormat = ApiSchema<"SubmissionFormat">;

/**
 * Ссылка на репозиторий github.com: `https://github.com/<владелец>/<репозиторий>`.
 * Повторяет проверку backend (`submission.repo_url.invalid`); публичность проверяет сервер.
 */
export const GITHUB_REPO_RE =
  /^(?:https?:\/\/)?(?:www\.)?github\.com\/[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})\/[A-Za-z0-9._-]{1,100}?(?:\.git)?\/?$/;

export const REPO_URL_HINT = "Нужна ссылка на репозиторий github.com вида https://github.com/владелец/репозиторий";

/** Схема формы сдачи (С4, С4а). Ограничения длины — как у `SubmissionCreate` в OpenAPI. */
export function submitSchema(format: SubmissionFormat) {
  return z.object({
    repo_url:
      format === "github"
        ? z
            .string()
            .trim()
            .min(1, "Вставьте ссылку на репозиторий GitHub")
            .max(500, "Не длиннее 500 символов")
            .regex(GITHUB_REPO_RE, REPO_URL_HINT)
        : z.string(),
    file_id:
      format === "file"
        ? z.string().min(1, "Загрузите файл работы")
        : format === "archive"
          ? z.string().min(1, "Выберите ZIP-архив проекта")
          : z.string(),
    comment: z.string().max(4000, "Не длиннее 4000 символов"),
  });
}

export type SubmitFormValues = z.infer<ReturnType<typeof submitSchema>>;

/** Тело `POST /api/student/assignments/{id}/submissions`. */
export function toSubmissionBody(format: SubmissionFormat, values: SubmitFormValues): ApiSchema<"SubmissionCreate"> {
  const comment = values.comment.trim() || null;
  return format === "github"
    ? { repo_url: values.repo_url.trim(), comment }
    : { file_id: values.file_id, comment };
}
