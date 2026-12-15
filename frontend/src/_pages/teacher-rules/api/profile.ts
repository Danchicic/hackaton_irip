import { queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";

import { apiDelete, apiGet, apiPatch, queryKeys, type ApiSchema } from "@/shared/api";

/** Предпочтения, которые ИИ вывел из ваших уточнений в чатах заданий. */
export const preferencesQuery = () =>
  queryOptions({
    queryKey: queryKeys.teacher.preferences(),
    queryFn: ({ signal }) => apiGet("/api/teacher/profile/preferences", { signal }),
  });

export function usePreferenceMutations() {
  const queryClient = useQueryClient();
  const onSuccess = () => queryClient.invalidateQueries({ queryKey: queryKeys.teacher.preferences() });
  return {
    update: useMutation({
      mutationFn: ({ id, body }: { id: string; body: ApiSchema<"PreferencePatch"> }) =>
        apiPatch("/api/teacher/profile/preferences/{preference_id}", { path: { preference_id: id }, body }),
      onSuccess,
    }),
    remove: useMutation({
      mutationFn: (id: string) =>
        apiDelete("/api/teacher/profile/preferences/{preference_id}", { path: { preference_id: id } }),
      onSuccess,
    }),
  };
}
