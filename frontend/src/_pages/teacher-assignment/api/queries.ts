import { queryOptions } from "@tanstack/react-query";

import { apiGet, queryKeys, type ApiQuery } from "@/shared/api";

export type SubmissionsQuery = NonNullable<ApiQuery<"/api/teacher/assignments/{assignment_id}/submissions", "get">>;

export const assignmentDetailQuery = (assignmentId: string) =>
  queryOptions({
    queryKey: queryKeys.teacher.assignment(assignmentId),
    queryFn: ({ signal }) =>
      apiGet("/api/teacher/assignments/{assignment_id}", { path: { assignment_id: assignmentId }, signal }),
  });

export const assignmentSubmissionsQuery = (assignmentId: string, query: SubmissionsQuery = {}) =>
  queryOptions({
    queryKey: queryKeys.teacher.assignmentSubmissions(assignmentId, query),
    queryFn: ({ signal }) =>
      apiGet("/api/teacher/assignments/{assignment_id}/submissions", {
        path: { assignment_id: assignmentId },
        query,
        signal,
      }),
  });

/** Сохранённые проверки (сценарии из чата по работе) опубликованной версии и черновика. */
export const assignmentScenariosQuery = (assignmentId: string) =>
  queryOptions({
    queryKey: queryKeys.teacher.assignmentScenarios(assignmentId),
    queryFn: ({ signal }) =>
      apiGet("/api/teacher/assignments/{assignment_id}/scenarios", { path: { assignment_id: assignmentId }, signal }),
  });

/** Пары похожих сдач: доля совпавшего собственного кода и фрагменты в обеих версиях. */
export const similarityQuery = (assignmentId: string) =>
  queryOptions({
    queryKey: queryKeys.teacher.assignmentSimilarity(assignmentId),
    queryFn: ({ signal }) =>
      apiGet("/api/teacher/assignments/{assignment_id}/similarity", { path: { assignment_id: assignmentId }, signal }),
  });
