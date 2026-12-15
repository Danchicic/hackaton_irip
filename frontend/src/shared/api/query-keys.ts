/**
 * Фабрика query keys TanStack Query. Ключ повторяет путь REST-ресурса,
 * поэтому `invalidateQueries({ queryKey: queryKeys.teacher.assignment(id) })`
 * инвалидирует и все вложенные ресурсы задания (черновик, сдачи, чат).
 *
 * Правила:
 * - ключи только отсюда, строковые ключи в компонентах не пишите;
 * - параметры списков (фильтры, сортировка, пагинация) — последним элементом-объектом;
 * - новый ресурс — новая функция рядом с соседями по пути API.
 */
type ListParams = Record<string, unknown>;

export const queryKeys = {
  /** Восстановление сессии при загрузке (`POST /api/auth/refresh`). */
  sessionBootstrap: () => ["session", "bootstrap"] as const,
  me: () => ["me"] as const,
  files: {
    limits: () => ["files", "limits"] as const,
  },

  teacher: {
    all: () => ["teacher"] as const,
    filters: () => ["teacher", "filters"] as const,
    teachingLoad: () => ["teacher", "teaching-load"] as const,
    assignments: () => ["teacher", "assignments"] as const,
    assignmentList: (params: ListParams = {}) => ["teacher", "assignments", "list", params] as const,
    assignment: (id: string) => ["teacher", "assignments", id] as const,
    assignmentDraft: (id: string) => ["teacher", "assignments", id, "draft"] as const,
    assignmentDraftChat: (id: string) => ["teacher", "assignments", id, "draft", "chat"] as const,
    assignmentSubmissions: (id: string, params: ListParams = {}) =>
      ["teacher", "assignments", id, "submissions", params] as const,
    assignmentScenarios: (id: string) => ["teacher", "assignments", id, "scenarios"] as const,
    assignmentSimilarity: (id: string) => ["teacher", "assignments", id, "similarity"] as const,

    submission: (sid: string) => ["teacher", "submissions", sid] as const,
    submissionAttempts: (sid: string) => ["teacher", "submissions", sid, "attempts"] as const,
    submissionQuestions: (sid: string) => ["teacher", "submissions", sid, "questions"] as const,
    submissionIndividualQuestions: (sid: string) =>
      ["teacher", "submissions", sid, "individual-questions"] as const,
    submissionFeedback: (sid: string) => ["teacher", "submissions", sid, "feedback"] as const,
    submissionChat: (sid: string) => ["teacher", "submissions", sid, "chat"] as const,
    submissionSourceFile: (sid: string, path: string, attemptId: string | null = null) =>
      ["teacher", "submissions", sid, "source", path, attemptId] as const,
    disciplineRules: (disciplineId: string) => ["teacher", "memory", disciplineId] as const,
    preferences: () => ["teacher", "profile", "preferences"] as const,
  },

  student: {
    all: () => ["student"] as const,
    disciplines: () => ["student", "disciplines"] as const,
    disciplineAssignments: (disciplineId: string) =>
      ["student", "disciplines", disciplineId, "assignments"] as const,
    assignment: (id: string) => ["student", "assignments", id] as const,
    submission: (assignmentId: string) => ["student", "assignments", assignmentId, "submission"] as const,
    stageLog: (assignmentId: string, stageCode: string) =>
      ["student", "assignments", assignmentId, "submission", "log", stageCode] as const,
  },
} as const;
