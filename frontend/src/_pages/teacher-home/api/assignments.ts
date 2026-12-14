import { apiDelete, apiGet, queryKeys, type ApiQuery, type ApiSchema } from "@/shared/api";

export type AssignmentListParams = ApiQuery<"/api/teacher/assignments", "get">;
export type AssignmentRow = ApiSchema<"TeacherAssignmentRow">;
export type AssignmentStatus = ApiSchema<"AssignmentStatus">;
export type TeacherFilters = ApiSchema<"TeacherFilters">;

type Signal = { signal: AbortSignal };

/** Список работ (`GET /api/teacher/assignments`). `limit: 0` — только `total` (счётчик фильтров). */
export const assignmentListQuery = (params: AssignmentListParams) => ({
  queryKey: queryKeys.teacher.assignmentList(params),
  queryFn: ({ signal }: Signal) => apiGet("/api/teacher/assignments", { query: params, signal }),
});

/** Значения панели фильтров (экран 1а). */
export const teacherFiltersQuery = () => ({
  queryKey: queryKeys.teacher.filters(),
  queryFn: ({ signal }: Signal) => apiGet("/api/teacher/filters", { signal }),
  staleTime: 5 * 60_000,
});

export const deleteAssignment = (id: string) =>
  apiDelete("/api/teacher/assignments/{assignment_id}", { path: { assignment_id: id } });
