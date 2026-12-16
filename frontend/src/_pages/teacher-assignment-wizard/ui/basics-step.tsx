"use client";

import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import {
  BASICS_FIELD_MAP,
  BASICS_FIELDS,
  BasicsFields,
  basicsSchema,
  basicsToApi,
  DRAFT_ERROR_MESSAGES,
  draftToBasics,
  EMPTY_BASICS,
  teachingLoadQuery,
  type AssignmentDraft,
  type BasicsValues,
} from "@/features/assignment-draft";
import { apiDelete, apiPatch, apiPost, getErrorMessage, queryKeys } from "@/shared/api";
import { routes } from "@/shared/config";
import { applyApiErrors, useSubmitLock } from "@/shared/lib/form";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Spinner } from "@/shared/ui/spinner";

import { wizardHref } from "../model/wizard-steps";

/**
 * Шаг 1 «Основное» (экран 2). «Далее» без задания создаёт его
 * (`POST /api/teacher/assignments`), с заданием — сохраняет изменения (`PATCH /draft`).
 * «Отмена» удаляет неопубликованное задание целиком.
 */
export function BasicsStep({ draft }: { draft: AssignmentDraft | null }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const teachingLoad = useQuery(teachingLoadQuery());
  const form = useForm<BasicsValues>({
    resolver: zodResolver(basicsSchema),
    defaultValues: draft ? draftToBasics(draft) : EMPTY_BASICS,
  });
  const { errors, isSubmitting, isDirty } = form.formState;

  const save = async (values: BasicsValues): Promise<AssignmentDraft> => {
    const body = basicsToApi(values);
    if (!draft) return apiPost("/api/teacher/assignments", { body });
    if (!isDirty) return draft;
    return apiPatch("/api/teacher/assignments/{assignment_id}/draft", {
      path: { assignment_id: draft.assignment_id },
      body,
    });
  };

  const lock = useSubmitLock();
  // повторное нажатие до перерисовки не отправляет форму второй раз (скрытый дубль)
  const onSubmit = lock(form.handleSubmit(async (values) => {
    try {
      const saved = await save(values);
      queryClient.setQueryData(queryKeys.teacher.assignmentDraft(saved.assignment_id), saved);
      const next = wizardHref(2, saved.assignment_id);
      // новое задание: шаг 1 без id из истории убираем, чтобы «Назад» вёл к черновику
      if (draft) router.push(next);
      else router.replace(next);
    } catch (error) {
      applyApiErrors(error, form.setError, {
        fields: BASICS_FIELDS,
        fieldMap: BASICS_FIELD_MAP,
        messages: DRAFT_ERROR_MESSAGES,
      });
    }
  }));

  const cancel = useMutation({
    mutationFn: async () => {
      if (draft) {
        await apiDelete("/api/teacher/assignments/{assignment_id}", { path: { assignment_id: draft.assignment_id } });
      }
    },
    onSuccess: () => {
      if (draft) {
        queryClient.removeQueries({ queryKey: queryKeys.teacher.assignment(draft.assignment_id) });
        toast.success("Черновик удалён");
      }
      router.push(routes.teacher.home());
    },
    onError: (error) => toast.error(getErrorMessage(error, DRAFT_ERROR_MESSAGES)),
  });

  const serverError = errors.root?.server?.message;

  return (
    <form noValidate onSubmit={onSubmit} className="flex flex-col gap-7">
      <div className="flex flex-col gap-6 rounded-xl border border-border bg-card p-5 sm:p-7">
        <BasicsFields form={form} teachingLoad={teachingLoad.data} variant="wizard" idPrefix="w" />
        {teachingLoad.isError && (
          <Alert variant="destructive">
            <AlertDescription>
              Не удалось загрузить дисциплины и группы.{" "}
              <button type="button" className="cursor-pointer underline" onClick={() => void teachingLoad.refetch()}>
                Повторить
              </button>
            </AlertDescription>
          </Alert>
        )}
        {serverError && (
          <Alert variant="destructive">
            <AlertDescription>{serverError}</AlertDescription>
          </Alert>
        )}
      </div>

      <div className="flex flex-wrap justify-between gap-3">
        <Button type="button" variant="outline" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
          {cancel.isPending && <Spinner data-icon="inline-start" aria-hidden="true" />}
          Отмена
        </Button>
        <Button type="submit" disabled={isSubmitting || cancel.isPending}>
          {isSubmitting && <Spinner data-icon="inline-start" aria-hidden="true" />}
          Далее
        </Button>
      </div>
    </form>
  );
}
