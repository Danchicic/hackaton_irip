import { queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";

import { apiDelete, apiGet, apiPatch, apiPost, queryKeys } from "@/shared/api";

export const teachingLoadQuery = () =>
  queryOptions({
    queryKey: queryKeys.teacher.teachingLoad(),
    queryFn: ({ signal }) => apiGet("/api/teacher/teaching-load", { signal }),
  });

/** Правила, которые преподаватель сохранил для дисциплины: AssignmentAgent учитывает их в каждом задании. */
export const disciplineRulesQuery = (disciplineId: string) =>
  queryOptions({
    queryKey: queryKeys.teacher.disciplineRules(disciplineId),
    queryFn: ({ signal }) => apiGet("/api/teacher/memory", { query: { discipline_id: disciplineId }, signal }),
  });

export function useRuleMutations(disciplineId: string) {
  const queryClient = useQueryClient();
  const onSuccess = () => queryClient.invalidateQueries({ queryKey: queryKeys.teacher.disciplineRules(disciplineId) });
  return {
    create: useMutation({
      mutationFn: (text: string) => apiPost("/api/teacher/memory", { body: { discipline_id: disciplineId, text } }),
      onSuccess,
    }),
    update: useMutation({
      mutationFn: ({ ruleId, text }: { ruleId: string; text: string }) =>
        apiPatch("/api/teacher/memory/{rule_id}", { path: { rule_id: ruleId }, body: { discipline_id: disciplineId, text } }),
      onSuccess,
    }),
    remove: useMutation({
      mutationFn: (ruleId: string) =>
        apiDelete("/api/teacher/memory/{rule_id}", { path: { rule_id: ruleId }, query: { discipline_id: disciplineId } }),
      onSuccess,
    }),
  };
}
