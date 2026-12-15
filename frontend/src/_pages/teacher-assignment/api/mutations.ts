import { useMutation, useQueryClient } from "@tanstack/react-query";

import { apiPost, queryKeys } from "@/shared/api";

/** Утвердить сценарий: после этого ReviewAgent выполняет его на новых сдачах и при перепроверке. */
export function useApproveScenario(assignmentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (scenarioId: string) =>
      apiPost("/api/teacher/assignments/{assignment_id}/scenarios/{scenario_id}/approve", {
        path: { assignment_id: assignmentId, scenario_id: scenarioId },
      }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignmentScenarios(assignmentId) }),
  });
}

/** «Запустить сравнение»: пересчитать сходство всех текущих сдач работы. */
export function useRunSimilarity(assignmentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiPost("/api/teacher/assignments/{assignment_id}/similarity/run", { path: { assignment_id: assignmentId } }),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignmentSimilarity(assignmentId) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignment(assignmentId) }),
      ]),
  });
}
