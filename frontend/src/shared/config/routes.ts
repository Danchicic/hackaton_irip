import type { ApiSchema } from "@/shared/api/request";

/**
 * Маршруты приложения. Ссылки собирайте только через эти функции,
 * чтобы не размазывать строки путей по слоям.
 * Добавляя страницу, добавьте сюда её маршрут.
 */
export const routes = {
  root: () => "/",
  login: () => "/login",
  forgotPassword: () => "/forgot-password",

  teacher: {
    /** Экраны 1, 1а — список работ. */
    home: () => "/teacher",
    /** Экраны 2–5 — мастер создания; шаг в query `?step=1..4`, задание после шага 1 — `?id=`. */
    newAssignment: () => "/teacher/assignments/new",
    /** Экран 6 — таблица студентов по работе. */
    assignment: (id: string) => `/teacher/assignments/${id}`,
    /** Экран 6а — редактирование опубликованной работы. */
    assignmentEdit: (id: string) => `/teacher/assignments/${id}/edit`,
    /** Экран 7 — работа студента: отчёт, чат, оценка. */
    submission: (submissionId: string) => `/teacher/submissions/${submissionId}`,
    /** Правила дисциплин: требования преподавателя ко всем работам дисциплины (память AssignmentAgent). */
    rules: () => "/teacher/rules",
  },

  student: {
    /** Экран С1 — мои предметы. */
    home: () => "/student",
    /** Экраны С2, С2а — предмет, список работ. */
    discipline: (disciplineId: string) => `/student/disciplines/${disciplineId}`,
    /** Экраны С3/С3а (до сдачи) и С5/С5а (после сдачи). */
    assignment: (assignmentId: string) => `/student/assignments/${assignmentId}`,
    /** Экран С3/С3а для уже сданной работы: задание и требования (ссылка с С5 «Открыть задание и требования»). */
    assignmentTask: (assignmentId: string) => `/student/assignments/${assignmentId}?view=task`,
    /** Экраны С4, С4а — сдача работы. */
    submit: (assignmentId: string) => `/student/assignments/${assignmentId}/submit`,
  },
} as const;

/** Роль пользователя из OpenAPI (`Me.role`). */
export type Role = ApiSchema<"Me">["role"];

/** Кабинет по роли: куда вести после входа. */
export function homeRouteForRole(role: Role): string {
  return role === "teacher" ? routes.teacher.home() : routes.student.home();
}
