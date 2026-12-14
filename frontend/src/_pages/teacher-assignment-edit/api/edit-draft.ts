import { apiDelete, apiPost, apiPut, queryKeys, type ApiRequestBody } from "@/shared/api";

type Signal = { signal: AbortSignal };

/**
 * Открытие экрана 6а: `POST /draft` идемпотентно возвращает черновик правки
 * (создаёт его из опубликованной версии, если черновика нет). Ключ — тот же, что у черновика,
 * поэтому `draft.updated` из чата перечитывает его.
 */
export const editDraftQuery = (id: string) => ({
  queryKey: queryKeys.teacher.assignmentDraft(id),
  queryFn: ({ signal }: Signal) =>
    apiPost("/api/teacher/assignments/{assignment_id}/draft", { path: { assignment_id: id }, signal }),
  // форма держит свои значения: фоновые перечитывания не нужны, но при каждом открытии — свежий черновик
  staleTime: Infinity,
  refetchOnMount: "always" as const,
  refetchOnWindowFocus: false,
});

export type DraftReplaceBody = ApiRequestBody<"/api/teacher/assignments/{assignment_id}/draft", "put">;

/** «Сохранить изменения»: замена черновика и публикация одной транзакцией. */
export const saveAndPublish = (id: string, body: DraftReplaceBody) =>
  apiPut("/api/teacher/assignments/{assignment_id}/draft", { path: { assignment_id: id }, body });

/** «Отмена»: удалить черновик правки, опубликованная версия не меняется. */
export const discardDraft = (id: string) =>
  apiDelete("/api/teacher/assignments/{assignment_id}/draft", { path: { assignment_id: id } });
