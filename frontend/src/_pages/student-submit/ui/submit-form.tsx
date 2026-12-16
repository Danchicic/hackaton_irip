"use client";

import { useId, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { apiPost, queryKeys, type ApiSchema } from "@/shared/api";
import { routes } from "@/shared/config";
import { applyApiErrors, useSubmitLock } from "@/shared/lib/form";
import { createIdempotencyKeys, IDEMPOTENCY_HEADER } from "@/shared/lib/idempotency";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Field, FieldDescription, FieldError, FieldLabel } from "@/shared/ui/field";
import { Input } from "@/shared/ui/input";
import { Spinner } from "@/shared/ui/spinner";
import { Textarea } from "@/shared/ui/textarea";

import { fileLimitsQuery } from "../api/files";
import { REPO_URL_HINT, submitSchema, toSubmissionBody, type SubmitFormValues } from "../model/submit-schema";
import { FileUploadField } from "./file-upload-field";

type Assignment = ApiSchema<"StudentAssignment">;

/** Тексты экрана по `code` Problem Details (`backend`: domain/submissions/rules.py, application/submissions). */
const SUBMIT_ERRORS: Record<string, string> = {
  "submission.deadline_passed": "Срок сдачи прошёл. Попросите преподавателя продлить дедлайн",
  "submission.repo_url.invalid": REPO_URL_HINT,
  "submission.repo_url.required": "Вставьте ссылку на репозиторий GitHub",
  "submission.repo_not_public": "Репозиторий не найден или закрыт: откройте его для чтения",
  "submission.file.required": "Загрузите файл работы",
  "submission.file.not_found": "Файл не найден, загрузите его ещё раз",
  "file.archive.corrupted": "Архив повреждён — соберите ZIP заново",
  "file.archive.bad_path": "В архиве есть пути за пределами проекта (../ или абсолютные)",
  "file.archive.symlink": "В архиве есть символические ссылки — уберите их",
  "file.archive.too_many_files": "В архиве слишком много файлов",
  "file.archive.too_large_unpacked": "Распакованный архив слишком большой",
  "file.archive.suspicious_ratio": "Архив подозрительно сильно сжат",
  "file.archive.encrypted": "Архив защищён паролем",
  "file.archive.empty": "В архиве нет файлов",
  "assignment.not_found": "Работа не найдена или снята с публикации",
};

/** Форма сдачи (С4 — ссылка на GitHub, С4а — файл) и комментарий преподавателю. */
export function SubmitForm({ assignment, previousRepoUrl }: { assignment: Assignment; previousRepoUrl?: string | null }) {
  const format = assignment.submission_format;
  const router = useRouter();
  const queryClient = useQueryClient();
  const repoHintId = useId();
  const fileErrorId = useId();
  const uploadKind = format === "archive" ? "project_archive" : "submission";
  const limits = useQuery({ ...fileLimitsQuery(), enabled: format !== "github" });
  const submissionLimit = limits.data?.items.find((item) => item.kind === uploadKind);

  const form = useForm<SubmitFormValues>({
    resolver: zodResolver(submitSchema(format)),
    defaultValues: { repo_url: previousRepoUrl ?? "", file_id: "", comment: "" },
  });
  const { errors } = form.formState;

  // повтор той же сдачи (двойное нажатие, обрыв связи) — тот же ключ: backend не создаст вторую попытку
  const [idempotency] = useState(createIdempotencyKeys);
  const lock = useSubmitLock();
  const submit = useMutation({
    mutationFn: (values: SubmitFormValues) => {
      const body = toSubmissionBody(format, values);
      return apiPost("/api/student/assignments/{assignment_id}/submissions", {
        path: { assignment_id: assignment.id },
        body,
        headers: { [IDEMPOTENCY_HEADER]: idempotency.keyFor(body) },
      });
    },
    onSuccess: (submission) => {
      idempotency.reset();
      queryClient.setQueryData(queryKeys.student.submission(assignment.id), submission);
      // сразу показываем С5, не дожидаясь перечитывания работы
      queryClient.setQueryData<Assignment>(queryKeys.student.assignment(assignment.id), (old) =>
        old
          ? {
              ...old,
              status: submission.status,
              submission: {
                status: submission.status,
                submitted_at: submission.attempt.submitted_at,
                attempt_number: submission.attempt.number,
              },
            }
          : old,
      );
      void queryClient.invalidateQueries({ queryKey: queryKeys.student.assignment(assignment.id), refetchType: "all" });
      void queryClient.invalidateQueries({ queryKey: queryKeys.student.disciplines() });
      toast.success(format === "file" ? "Работа отправлена на проверку" : "Работа отправлена: начинаем сборку");
      router.push(routes.student.assignment(assignment.id));
    },
    onError: (error) =>
      applyApiErrors(error, form.setError, {
        fields: format === "github" ? ["repo_url", "comment"] : ["file_id", "comment"],
        messages: SUBMIT_ERRORS,
      }),
  });

  const onSubmit = lock(form.handleSubmit((values) => submit.mutateAsync(values).catch(() => undefined)));
  const serverError = errors.root?.server?.message;
  const blocked = !assignment.can_submit;
  const [uploading, setUploading] = useState(false);

  return (
    <form noValidate onSubmit={onSubmit} className="flex flex-col gap-6">
      <section className="flex flex-col gap-6 rounded-xl border border-border bg-card p-5 sm:p-7">
        {format === "github" ? (
          <Field data-invalid={Boolean(errors.repo_url)} className="gap-1.5">
            <FieldLabel htmlFor="u-repo">Ссылка на репозиторий GitHub</FieldLabel>
            <Input
              id="u-repo"
              type="url"
              inputMode="url"
              autoComplete="off"
              spellCheck={false}
              placeholder="https://github.com/…"
              aria-invalid={Boolean(errors.repo_url)}
              aria-describedby={repoHintId}
              {...form.register("repo_url")}
            />
            <FieldDescription id={repoHintId} className="text-xs">
              Репозиторий должен быть открыт для чтения — агент развернёт его на виртуальной машине.
            </FieldDescription>
            <FieldError errors={[errors.repo_url]} />
          </Field>
        ) : (
          <div className="flex flex-col gap-1.5">
            <FileUploadField
              kind={uploadKind}
              label={format === "archive" ? "ZIP-архив проекта" : "Файл работы"}
              limit={submissionLimit}
              invalid={Boolean(errors.file_id)}
              describedBy={errors.file_id ? fileErrorId : undefined}
              onChange={(fileId) => {
                form.setValue("file_id", fileId, { shouldValidate: form.formState.isSubmitted && fileId !== "" });
                if (fileId) form.clearErrors("file_id");
              }}
              onError={(message) => form.setError("file_id", { type: "upload", message })}
              onUploadingChange={setUploading}
            />
            <FieldError id={fileErrorId} errors={[errors.file_id]} />
          </div>
        )}

        <Field data-invalid={Boolean(errors.comment)} className="gap-1.5">
          <FieldLabel htmlFor="u-note" className="gap-1">
            Комментарий преподавателю <span className="font-normal text-muted-foreground">— необязательно</span>
          </FieldLabel>
          <Textarea id="u-note" rows={3} aria-invalid={Boolean(errors.comment)} {...form.register("comment")} />
          <FieldError errors={[errors.comment]} />
        </Field>
      </section>

      <p className="m-0 text-[13px] text-muted-foreground">
        После отправки работа автоматически проверяется на дубликаты и выполнение требований.
      </p>

      {(serverError || blocked) && (
        <Alert variant="destructive">
          <AlertDescription>
            {serverError ?? "Срок сдачи прошёл. Чтобы сдать работу, попросите преподавателя продлить дедлайн."}
          </AlertDescription>
        </Alert>
      )}

      <div className="flex flex-wrap justify-between gap-3">
        <Button variant="outline" asChild className="px-5">
          <Link href={routes.student.assignment(assignment.id)} className="text-foreground no-underline hover:text-foreground">
            Отмена
          </Link>
        </Button>
        <Button type="submit" disabled={submit.isPending || blocked || uploading}>
          {submit.isPending && <Spinner data-icon="inline-start" aria-hidden="true" />}
          Отправить на проверку
        </Button>
      </div>
    </form>
  );
}
