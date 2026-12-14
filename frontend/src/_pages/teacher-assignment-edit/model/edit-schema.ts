import type { Path } from "react-hook-form";
import { z } from "zod";

import { basicsSchema, basicsToApi, draftToBasics, type AssignmentDraft, type Question } from "@/features/assignment-draft";

import type { DraftReplaceBody } from "../api/edit-draft";

const requirementRow = z.object({
  id: z.string().nullable(),
  text: z.string().trim().min(1, "Введите формулировку").max(1000, "Не длиннее 1000 символов"),
  check_hint: z.string().nullable(),
});

const openRow = z.object({
  id: z.string().nullable(),
  text: z.string().trim().min(1, "Введите текст вопроса").max(1000, "Не длиннее 1000 символов"),
  reference_answer: z.string().nullable(),
});

const closedRow = z.object({
  id: z.string(),
  text: z.string(),
  options: z.array(z.string()).nullable(),
  correct_option: z.number().nullable(),
  reference_answer: z.string().nullable(),
});

/** Форма экрана 6а: основное, требования, открытые и закрытые вопросы, видимость пула. */
export const editSchema = basicsSchema.extend({
  open_pool_visible: z.boolean(),
  requirements: z.array(requirementRow),
  open_questions: z.array(openRow),
  closed_questions: z.array(closedRow),
});

export type EditValues = z.infer<typeof editSchema>;
export type OpenRow = z.infer<typeof openRow>;
export type ClosedRow = z.infer<typeof closedRow>;

export const toOpenRow = (q: Question): OpenRow => ({ id: q.id, text: q.text, reference_answer: q.reference_answer });
export const toClosedRow = (q: Question): ClosedRow => ({
  id: q.id,
  text: q.text,
  options: q.options,
  correct_option: q.correct_option,
  reference_answer: q.reference_answer,
});

export function draftToEdit(draft: AssignmentDraft): EditValues {
  return {
    ...draftToBasics(draft),
    open_pool_visible: draft.open_pool_visible,
    requirements: draft.requirements.map((r) => ({ id: r.id, text: r.text, check_hint: r.check_hint })),
    open_questions: draft.questions.filter((q) => q.kind === "open").map(toOpenRow),
    closed_questions: draft.questions.filter((q) => q.kind === "closed").map(toClosedRow),
  };
}

/** Значения формы → `DraftReplace`. Порядок вопросов: сначала открытые, затем закрытые. */
export function editToReplace(values: EditValues, publish: boolean): DraftReplaceBody {
  return {
    ...basicsToApi(values),
    open_pool_visible: values.open_pool_visible,
    requirements: values.requirements.map((r) => ({ id: r.id, text: r.text.trim(), check_hint: r.check_hint })),
    questions: [
      ...values.open_questions.map((q) => ({
        id: q.id,
        kind: "open" as const,
        text: q.text.trim(),
        reference_answer: q.reference_answer,
      })),
      ...values.closed_questions.map((q) => ({
        id: q.id,
        kind: "closed" as const,
        text: q.text,
        options: q.options,
        correct_option: q.correct_option,
        reference_answer: q.reference_answer,
      })),
    ],
    publish,
  };
}

/**
 * Ключи `errors` сервера → поля формы. Вопросы в запросе идут одним списком
 * (открытые, затем закрытые), поэтому индекс пересчитывается.
 */
export function errorFieldMap(values: EditValues, keys: string[]): Partial<Record<string, Path<EditValues>>> {
  const map: Partial<Record<string, Path<EditValues>>> = { deadline_date: "deadline", methodology_file_id: "methodology" };
  const openCount = values.open_questions.length;
  for (const key of keys) {
    const req = /^requirements\.(\d+)\.text$/.exec(key);
    if (req) map[key] = `requirements.${Number(req[1])}.text` as const;
    const q = /^questions\.(\d+)\.text$/.exec(key);
    if (q) {
      const i = Number(q[1]);
      map[key] = i < openCount ? (`open_questions.${i}.text` as const) : (`closed_questions.${i - openCount}.text` as const);
    }
  }
  return map;
}
