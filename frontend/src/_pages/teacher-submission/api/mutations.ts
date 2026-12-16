import { useMutation, useQueryClient } from "@tanstack/react-query";

import { apiPatch, apiPost, apiPut, queryKeys, type ApiRequestBody } from "@/shared/api";

export type GradeInput = ApiRequestBody<"/api/teacher/submissions/{submission_id}/grade", "put">;

/** `PUT …/grade`: оценка 1–5 и комментарий. Обновляет сдачу, таблицу работы и список работ. */
export function useSaveGrade(submissionId: string, assignmentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: GradeInput) =>
      apiPut("/api/teacher/submissions/{submission_id}/grade", { path: { submission_id: submissionId }, body }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.teacher.submission(submissionId) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignment(assignmentId) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignmentList() }),
      ]);
    },
  });
}

/** «Показать студенту» / «Скрыть от студента» для всех индивидуальных вопросов. */
export function useIndividualQuestionsVisibility(submissionId: string) {
  const queryClient = useQueryClient();
  const queryKey = queryKeys.teacher.submissionIndividualQuestions(submissionId);
  return useMutation({
    mutationFn: (visible: boolean) =>
      apiPost("/api/teacher/submissions/{submission_id}/individual-questions/visibility", {
        path: { submission_id: submissionId },
        body: { visible },
      }),
    onSuccess: (data) => queryClient.setQueryData(queryKey, data),
  });
}

/** «Показать студенту» / «Скрыть от студента» для всех замечаний. */
export function useFeedbackVisibility(submissionId: string) {
  const queryClient = useQueryClient();
  const queryKey = queryKeys.teacher.submissionFeedback(submissionId);
  return useMutation({
    mutationFn: (visible: boolean) =>
      apiPost("/api/teacher/submissions/{submission_id}/feedback/visibility", {
        path: { submission_id: submissionId },
        body: { visible },
      }),
    onSuccess: (data) => queryClient.setQueryData(queryKey, data),
  });
}

/** «Сгенерировать ещё»: `202`, результат — событие `individual_questions.updated`. */
export function useGenerateIndividualQuestions(submissionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiPost("/api/teacher/submissions/{submission_id}/individual-questions/generate", {
        path: { submission_id: submissionId },
      }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.teacher.submissionIndividualQuestions(submissionId) }),
  });
}

/** Повторная проверка ReviewAgent (новый `review_run`, прежний отчёт сохраняется). */
export function useRerunReview(submissionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiPost("/api/teacher/submissions/{submission_id}/review/rerun", { path: { submission_id: submissionId } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.teacher.submission(submissionId) }),
  });
}

export type IndividualQuestionPatch = ApiRequestBody<
  "/api/teacher/submissions/{submission_id}/individual-questions/{question_id}",
  "patch"
>;

/** Правка одного вопроса по работе: текст и/или видимость только этого вопроса студенту. */
export function useUpdateIndividualQuestion(submissionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ questionId, body }: { questionId: string; body: IndividualQuestionPatch }) =>
      apiPatch("/api/teacher/submissions/{submission_id}/individual-questions/{question_id}", {
        path: { submission_id: submissionId, question_id: questionId },
        body,
      }),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: queryKeys.teacher.submissionIndividualQuestions(submissionId) }),
  });
}

/** Повтор расчёта вероятности ИИ-генерации по сохранённому входу: `202`, итог — событие `ai_detection.updated`. */
export function useRerunAiDetection(submissionId: string, assignmentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      apiPost("/api/teacher/submissions/{submission_id}/ai-detection/rerun", { path: { submission_id: submissionId } }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.teacher.submission(submissionId) }),
        queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignment(assignmentId) }),
      ]);
    },
  });
}
