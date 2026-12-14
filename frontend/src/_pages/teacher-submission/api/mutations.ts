import { useMutation, useQueryClient } from "@tanstack/react-query";

import { apiPost, apiPut, queryKeys, type ApiRequestBody } from "@/shared/api";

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
