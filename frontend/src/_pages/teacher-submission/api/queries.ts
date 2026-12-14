import { queryOptions } from "@tanstack/react-query";

import { apiGet, queryKeys } from "@/shared/api";

const path = (submissionId: string) => ({ submission_id: submissionId });

export const submissionQuery = (submissionId: string) =>
  queryOptions({
    queryKey: queryKeys.teacher.submission(submissionId),
    queryFn: ({ signal }) => apiGet("/api/teacher/submissions/{submission_id}", { path: path(submissionId), signal }),
  });

/** Вкладка «Предварительные вопросы и ответы»: вопросы задания с эталонными ответами. */
export const submissionQuestionsQuery = (submissionId: string) =>
  queryOptions({
    queryKey: queryKeys.teacher.submissionQuestions(submissionId),
    queryFn: ({ signal }) =>
      apiGet("/api/teacher/submissions/{submission_id}/questions", { path: path(submissionId), signal }),
  });

/** Вкладка «Вопросы по работе студента». */
export const individualQuestionsQuery = (submissionId: string) =>
  queryOptions({
    queryKey: queryKeys.teacher.submissionIndividualQuestions(submissionId),
    queryFn: ({ signal }) =>
      apiGet("/api/teacher/submissions/{submission_id}/individual-questions", { path: path(submissionId), signal }),
  });

/** Вкладка «Замечания студенту». */
export const feedbackQuery = (submissionId: string) =>
  queryOptions({
    queryKey: queryKeys.teacher.submissionFeedback(submissionId),
    queryFn: ({ signal }) =>
      apiGet("/api/teacher/submissions/{submission_id}/feedback", { path: path(submissionId), signal }),
  });
