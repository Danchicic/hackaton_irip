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
