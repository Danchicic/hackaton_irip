import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { apiPost, buildUrl, getErrorMessage, http, queryKeys } from "@/shared/api";

import type { StageCode } from "../model/pipeline";

/**
 * `GET /api/student/assignments/{id}/submission/pipeline/stages/{code}/log` — полный лог этапа (text/plain).
 * Ключ вложен в ключ сдачи: события WS, инвалидирующие сдачу, перечитывают и открытый лог.
 */
export const stageLogQuery = (assignmentId: string, code: StageCode) => ({
  queryKey: queryKeys.student.stageLog(assignmentId, code),
  queryFn: async ({ signal }: { signal: AbortSignal }) => {
    const response = await http.get<string>(
      buildUrl("/api/student/assignments/{assignment_id}/submission/pipeline/stages/{code}/log", {
        assignment_id: assignmentId,
        code,
      }),
      { signal, responseType: "text", headers: { Accept: "text/plain" } },
    );
    return response.data;
  },
});

/** «Запустить заново»: новый запуск пайплайна для текущей попытки. */
export function useRerunPipeline(assignmentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiPost("/api/student/assignments/{assignment_id}/submission/pipeline/rerun", {
        path: { assignment_id: assignmentId },
      }),
    onSuccess: (submission) => {
      queryClient.setQueryData(queryKeys.student.submission(assignmentId), submission);
      void queryClient.invalidateQueries({ queryKey: queryKeys.student.assignment(assignmentId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.student.disciplines() });
      toast.success("Сборка запущена заново");
    },
    onError: (error) =>
      toast.error(
        getErrorMessage(error, {
          "pipeline.rerun.not_allowed": "Перезапуск доступен только после неудачного развёртывания",
        }),
      ),
  });
}
