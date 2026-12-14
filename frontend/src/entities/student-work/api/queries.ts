import { apiGet, queryKeys } from "@/shared/api";

/** `GET /api/student/assignments/{id}` — опубликованная версия работы и краткое состояние сдачи (С3, С4, С5). */
export const studentAssignmentQuery = (assignmentId: string) => ({
  queryKey: queryKeys.student.assignment(assignmentId),
  queryFn: ({ signal }: { signal: AbortSignal }) =>
    apiGet("/api/student/assignments/{assignment_id}", { path: { assignment_id: assignmentId }, signal }),
});

/** `GET /api/student/assignments/{id}/submission` — текущая попытка, пайплайн, вопросы, оценка (С5, С5а). */
export const studentSubmissionQuery = (assignmentId: string) => ({
  queryKey: queryKeys.student.submission(assignmentId),
  queryFn: ({ signal }: { signal: AbortSignal }) =>
    apiGet("/api/student/assignments/{assignment_id}/submission", { path: { assignment_id: assignmentId }, signal }),
});
