import { z } from "zod";

/** Ограничения `GradeUpdate` (OpenAPI): `value` 1–5, `comment` до 4000 символов. */
export const gradeSchema = z.object({
  value: z
    .number({ error: "Выберите оценку" })
    .int()
    .min(1, { error: "Выберите оценку" })
    .max(5, { error: "Выберите оценку" }),
  comment: z.string().trim().max(4000, { error: "Не больше 4000 символов" }),
});

export type GradeFormInput = z.input<typeof gradeSchema>;
export type GradeFormValues = z.output<typeof gradeSchema>;

export const GRADE_VALUES = [1, 2, 3, 4, 5] as const;
