import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";

import {
  apiDelete,
  apiGet,
  apiPatch,
  apiPost,
  apiPut,
  queryKeys,
  type ApiRequestBody,
  type ApiSchema,
} from "@/shared/api";

export type AssignmentDraft = ApiSchema<"AssignmentDraft">;
export type Requirement = ApiSchema<"Requirement">;
export type Question = ApiSchema<"Question">;
export type QuestionKind = ApiSchema<"QuestionKind">;
export type SubmissionFormat = ApiSchema<"SubmissionFormat">;
export type LockableField = ApiSchema<"LockableField">;
export type FeedbackMode = ApiSchema<"FeedbackMode">;
export type FileInfo = ApiSchema<"FileInfo">;
export type TeachingLoad = ApiSchema<"TeachingLoad">;
export type FileLimit = ApiSchema<"FileLimit">;

type Signal = { signal: AbortSignal };

/** Дисциплины и группы преподавателя для выпадающих списков (5.3). */
export const teachingLoadQuery = () => ({
  queryKey: queryKeys.teacher.teachingLoad(),
  queryFn: ({ signal }: Signal) => apiGet("/api/teacher/teaching-load", { signal }),
  staleTime: 5 * 60_000,
});

/** Ограничения файлов по `kind` (`GET /api/files/limits`). */
export const fileLimitsQuery = () => ({
  queryKey: queryKeys.files.limits(),
  queryFn: ({ signal }: Signal) => apiGet("/api/files/limits", { signal }),
  staleTime: 30 * 60_000,
});

/** Черновик задания в мастере (`GET /draft`). */
export const draftQuery = (id: string) => ({
  queryKey: queryKeys.teacher.assignmentDraft(id),
  queryFn: ({ signal }: Signal) =>
    apiGet("/api/teacher/assignments/{assignment_id}/draft", { path: { assignment_id: id }, signal }),
});

/** История чата AssignmentAgent: нужна, чтобы узнать `chat_id` до первого запроса. */
export const draftChatQuery = (id: string) => ({
  queryKey: queryKeys.teacher.assignmentDraftChat(id),
  queryFn: ({ signal }: Signal) =>
    apiGet("/api/teacher/assignments/{assignment_id}/draft/chat/messages", {
      path: { assignment_id: id },
      signal,
    }),
});

/**
 * После публикации или отмены черновика: перечитать списки и карточку работы,
 * но не трогать запрос черновика — иначе он пересоздаст черновик (`POST /draft` на 6а)
 * или получит 404 (мастер). Черновик при следующем открытии загрузится заново.
 */
export function refreshAfterDraftClosed(queryClient: QueryClient, id: string) {
  const draftKey = queryKeys.teacher.assignmentDraft(id);
  void queryClient.invalidateQueries({
    queryKey: queryKeys.teacher.assignments(),
    predicate: (q) => !draftKey.every((part, i) => q.queryKey[i] === part),
  });
}

/** Загрузка стартового кода задания (`POST /api/files`, `kind=template`, ZIP). */
export function uploadTemplate(file: File) {
  const body = new FormData();
  body.append("file", file);
  body.append("kind", "template");
  return apiPost("/api/files", { body });
}

/** Загрузка методички (`POST /api/files`, `kind=methodology`). */
export function uploadMethodology(file: File) {
  const body = new FormData();
  body.append("file", file);
  body.append("kind", "methodology");
  return apiPost("/api/files", { body });
}

type RequirementCreate = ApiRequestBody<"/api/teacher/assignments/{assignment_id}/draft/requirements", "post">;
type RequirementPatch = ApiRequestBody<
  "/api/teacher/assignments/{assignment_id}/draft/requirements/{requirement_id}",
  "patch"
>;
type QuestionCreate = ApiRequestBody<"/api/teacher/assignments/{assignment_id}/draft/questions", "post">;
type QuestionPatch = ApiRequestBody<"/api/teacher/assignments/{assignment_id}/draft/questions/{question_id}", "patch">;
export type DraftPatch = ApiRequestBody<"/api/teacher/assignments/{assignment_id}/draft", "patch">;

/**
 * Мутации пунктов черновика (мастер, шаги 2–3). После каждой — черновик
 * обновляется в кэше: ответ сервера кладётся сразу, затем ключ инвалидируется.
 */
export function useDraftMutations(id: string) {
  const queryClient = useQueryClient();
  const key = queryKeys.teacher.assignmentDraft(id);
  const path = { assignment_id: id };

  const update = (fn: (draft: AssignmentDraft) => AssignmentDraft) =>
    queryClient.setQueryData<AssignmentDraft>(key, (draft) => (draft ? fn(draft) : draft));
  const settle = () => queryClient.invalidateQueries({ queryKey: key });

  const patchDraft = useMutation({
    mutationFn: (body: DraftPatch) => apiPatch("/api/teacher/assignments/{assignment_id}/draft", { path, body }),
    onSuccess: (draft) => queryClient.setQueryData(key, draft),
  });

  const addRequirement = useMutation({
    mutationFn: (body: RequirementCreate) =>
      apiPost("/api/teacher/assignments/{assignment_id}/draft/requirements", { path, body }),
    onSuccess: (req) => update((d) => ({ ...d, requirements: [...d.requirements, req] })),
    onSettled: settle,
  });

  const updateRequirement = useMutation({
    mutationFn: ({ rid, body }: { rid: string; body: RequirementPatch }) =>
      apiPatch("/api/teacher/assignments/{assignment_id}/draft/requirements/{requirement_id}", {
        path: { ...path, requirement_id: rid },
        body,
      }),
    onSuccess: (req) =>
      update((d) => ({ ...d, requirements: d.requirements.map((r) => (r.id === req.id ? req : r)) })),
    onSettled: settle,
  });

  const deleteRequirement = useMutation({
    mutationFn: (rid: string) =>
      apiDelete("/api/teacher/assignments/{assignment_id}/draft/requirements/{requirement_id}", {
        path: { ...path, requirement_id: rid },
      }),
    onSuccess: (_, rid) => update((d) => ({ ...d, requirements: d.requirements.filter((r) => r.id !== rid) })),
    onSettled: settle,
  });

  const reorderRequirements = useMutation({
    mutationFn: (ids: string[]) =>
      apiPut("/api/teacher/assignments/{assignment_id}/draft/requirements/order", { path, body: { ids } }),
    onMutate: (ids) =>
      update((d) => {
        const byId = new Map(d.requirements.map((r) => [r.id, r]));
        const ordered = ids.map((rid) => byId.get(rid)).filter((r): r is Requirement => r !== undefined);
        return { ...d, requirements: ordered };
      }),
    onSuccess: (list) => update((d) => ({ ...d, requirements: list.items })),
    onSettled: settle,
  });

  const addQuestion = useMutation({
    mutationFn: (body: QuestionCreate) =>
      apiPost("/api/teacher/assignments/{assignment_id}/draft/questions", { path, body }),
    onSuccess: (q) => update((d) => ({ ...d, questions: [...d.questions, q] })),
    onSettled: settle,
  });

  const updateQuestion = useMutation({
    mutationFn: ({ qid, body }: { qid: string; body: QuestionPatch }) =>
      apiPatch("/api/teacher/assignments/{assignment_id}/draft/questions/{question_id}", {
        path: { ...path, question_id: qid },
        body,
      }),
    onSuccess: (q) => update((d) => ({ ...d, questions: d.questions.map((x) => (x.id === q.id ? q : x)) })),
    onSettled: settle,
  });

  const deleteQuestion = useMutation({
    mutationFn: (qid: string) =>
      apiDelete("/api/teacher/assignments/{assignment_id}/draft/questions/{question_id}", {
        path: { ...path, question_id: qid },
      }),
    onSuccess: (_, qid) => update((d) => ({ ...d, questions: d.questions.filter((q) => q.id !== qid) })),
    onSettled: settle,
  });

  return {
    patchDraft,
    addRequirement,
    updateRequirement,
    deleteRequirement,
    reorderRequirements,
    addQuestion,
    updateQuestion,
    deleteQuestion,
  };
}
