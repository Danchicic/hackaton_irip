import { queryOptions } from "@tanstack/react-query";

import { apiGet, queryKeys } from "@/shared/api";

/** Файл проверенной версии работы студента (снимок попытки: коммит или нормализованный ZIP). */
export const sourceFileQuery = (submissionId: string, filePath: string, attemptId: string | null = null) =>
  queryOptions({
    queryKey: queryKeys.teacher.submissionSourceFile(submissionId, filePath, attemptId),
    queryFn: ({ signal }) =>
      apiGet("/api/teacher/submissions/{submission_id}/source/file", {
        path: { submission_id: submissionId },
        query: { path: filePath, ...(attemptId ? { attempt_id: attemptId } : {}) },
        signal,
      }),
    staleTime: Infinity,
  });
