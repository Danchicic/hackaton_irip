import { z } from "zod";

/** Валидация формы входа. Ограничения длины — как у `LoginRequest` в OpenAPI. */
export const loginSchema = z.object({
  login: z.string().trim().min(1, "Введите логин").max(100, "Не длиннее 100 символов"),
  password: z.string().min(1, "Введите пароль").max(200, "Не длиннее 200 символов"),
});

export type LoginFormValues = z.infer<typeof loginSchema>;
