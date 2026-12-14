import { apiGet, queryKeys } from "@/shared/api";

/** `GET /api/student/disciplines/{id}/assignments` — предмет и список работ (С2, С2а). */
export const disciplineAssignmentsQuery = (disciplineId: string) => ({
  queryKey: queryKeys.student.disciplineAssignments(disciplineId),
  queryFn: ({ signal }: { signal: AbortSignal }) =>
    apiGet("/api/student/disciplines/{discipline_id}/assignments", {
      path: { discipline_id: disciplineId },
      signal,
    }),
});
