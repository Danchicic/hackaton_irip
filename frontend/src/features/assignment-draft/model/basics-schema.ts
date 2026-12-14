import { z } from "zod";

import { inputToIsoDate, isoDateToInput } from "@/shared/lib/date";

import type { AssignmentDraft, SubmissionFormat } from "../api/draft-api";

const fileInfoSchema = z.object({
  id: z.string(),
  original_name: z.string(),
  content_type: z.string(),
  size_bytes: z.number(),
  page_count: z.number().nullable(),
});

/**
 * Основные данные работы — шаг 1 мастера и блок «Основное» экрана 6а.
 * Дедлайн вводится датой «ДД.ММ.ГГГГ» (`docs/backend/prd.md` 3.4).
 * Проверка «дедлайн в будущем» — на сервере (`assignment.deadline.past`),
 * здесь только формат и существование даты.
 */
export const basicsSchema = z.object({
  title: z.string().trim().min(1, "Введите название").max(200, "Не длиннее 200 символов"),
  discipline_id: z.string().min(1, "Выберите дисциплину"),
  group_id: z.string().min(1, "Выберите группу"),
  deadline: z
    .string()
    .trim()
    .min(1, "Укажите дедлайн")
    .refine((v) => inputToIsoDate(v) !== null, "Дата в формате ДД.ММ.ГГГГ"),
  submission_format: z.enum(["github", "file"] satisfies SubmissionFormat[]),
  methodology: fileInfoSchema.nullable(),
});

export type BasicsValues = z.infer<typeof basicsSchema>;

export const EMPTY_BASICS: BasicsValues = {
  title: "",
  discipline_id: "",
  group_id: "",
  deadline: "",
  submission_format: "github",
  methodology: null,
};

/** Черновик → значения формы. */
export function draftToBasics(draft: AssignmentDraft): BasicsValues {
  return {
    title: draft.title,
    discipline_id: draft.discipline.id,
    group_id: draft.group.id,
    deadline: isoDateToInput(draft.deadline_date),
    submission_format: draft.submission_format,
    methodology: draft.methodology,
  };
}

/** Значения формы → поля API (`AssignmentCreate`, `DraftPatch`, `DraftReplace`). */
export function basicsToApi(values: BasicsValues) {
  return {
    title: values.title.trim(),
    discipline_id: values.discipline_id,
    group_id: values.group_id,
    // схема уже проверила дату
    deadline_date: inputToIsoDate(values.deadline) ?? "",
    submission_format: values.submission_format,
    methodology_file_id: values.methodology?.id ?? null,
  };
}

/** Ключи `errors` Problem Details → поля формы. */
export const BASICS_FIELD_MAP = {
  title: "title",
  discipline_id: "discipline_id",
  group_id: "group_id",
  deadline_date: "deadline",
  submission_format: "submission_format",
  methodology_file_id: "methodology",
} as const satisfies Record<string, keyof BasicsValues>;

export const BASICS_FIELDS = Object.keys(EMPTY_BASICS) as (keyof BasicsValues)[];

/** Тексты экранов по `code` Problem Details мастера и 6а. */
export const DRAFT_ERROR_MESSAGES: Record<string, string> = {
  "assignment.deadline.past": "Дедлайн должен быть в будущем",
  "assignment.title.empty": "Введите название",
  "assignment.title.too_long": "Название слишком длинное",
  "assignment.teaching_load.not_found": "У вас нет нагрузки по этой дисциплине в выбранной группе",
  "assignment.edit.locked_field": "По работе уже есть сдачи: дисциплину, группу и формат менять нельзя",
  "assignment.publish.no_requirements": "Добавьте хотя бы одно требование",
  "assignment.publish.no_title": "Укажите название работы",
  "assignment.publish.deadline_passed": "Дедлайн уже прошёл — измените его на шаге «Основное»",
  "assignment.publish.not_draft": "Эта версия уже опубликована",
  "assignment.not_found": "Работа не найдена",
  "assignment.draft.not_found": "Черновик не найден",
  "requirement.text.empty": "Введите формулировку",
  "requirement.order.mismatch": "Список требований изменился, обновите страницу",
  "question.text.empty": "Введите текст вопроса",
  "question.options.too_few": "Нужно минимум два варианта ответа",
  "question.correct_option.invalid": "Отметьте верный вариант",
  "file.too_large": "Файл слишком большой",
  "file.unsupported_type": "Этот тип файла не поддерживается",
  "file.empty": "Файл пустой",
};

export const SUBMISSION_FORMAT_LABELS: Record<SubmissionFormat, string> = {
  github: "Ссылка на GitHub",
  file: "Файл",
};
