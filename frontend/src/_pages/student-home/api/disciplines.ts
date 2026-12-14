import { apiGet, queryKeys } from "@/shared/api";

/** `GET /api/student/disciplines` — карточки предметов (С1). */
export const studentDisciplinesQuery = () => ({
  queryKey: queryKeys.student.disciplines(),
  queryFn: ({ signal }: { signal: AbortSignal }) => apiGet("/api/student/disciplines", { signal }),
});
