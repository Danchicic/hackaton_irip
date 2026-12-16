"use client"

import { useId } from "react"
import { Controller, useForm } from "react-hook-form"
import { zodResolver } from "@hookform/resolvers/zod"
import { toast } from "sonner"
import { cn } from "cn"

import { useTimeZone } from "@/shared/auth"
import { formatDateTime } from "@/shared/lib/date"
import { applyApiErrors, useSubmitLock } from "@/shared/lib/form"
import { Button } from "@/shared/ui/button"
import { Field, FieldError, FieldLabel } from "@/shared/ui/field"
import { SectionCard } from "@/shared/ui/section-card"
import { Spinner } from "@/shared/ui/spinner"
import { Textarea } from "@/shared/ui/textarea"

import { useSaveGrade } from "../api/mutations"
import { GRADE_VALUES, gradeSchema, type GradeFormInput, type GradeFormValues } from "../model/grade-schema"
import type { TeacherSubmission } from "../model/metrics"

/**
 * «Оценка»: кнопки 1–5, комментарий студенту, «Сохранить оценку».
 * Итоговую оценку ставит преподаватель; сигналы проверки её не меняют.
 */
export function GradeCard({ submission }: { submission: TeacherSubmission }) {
  const timeZone = useTimeZone()
  const headingId = useId()
  const commentId = useId()
  const errorId = useId()
  const save = useSaveGrade(submission.id, submission.assignment.id)
  const form = useForm<GradeFormInput, unknown, GradeFormValues>({
    resolver: zodResolver(gradeSchema),
    defaultValues: { value: submission.grade?.value, comment: submission.grade?.comment ?? "" },
  })
  const { errors } = form.formState
  const lock = useSubmitLock()

  // ошибка ввода (нет оценки) не сбрасывает комментарий: форма остаётся на месте, исправляется одно поле
  const onSubmit = lock(form.handleSubmit((values) =>
    save.mutateAsync({ value: values.value, comment: values.comment || null }).then(
      (grade) => {
        form.reset({ value: grade.value, comment: grade.comment ?? "" })
        toast.success("Оценка сохранена")
      },
      (error: unknown) => {
        applyApiErrors(error, form.setError, { fields: ["value", "comment"] })
      }
    )
  ))

  return (
    <SectionCard>
      <form onSubmit={onSubmit} noValidate>
        <h2 id={headingId} className="m-0 text-base font-semibold">
          Оценка
        </h2>
        <Controller
          control={form.control}
          name="value"
          render={({ field, fieldState }) => (
            <>
              <div
                role="group"
                aria-labelledby={headingId}
                aria-describedby={fieldState.error ? errorId : undefined}
                className="mt-3 grid grid-cols-5 gap-2"
              >
                {GRADE_VALUES.map((value) => {
                  const pressed = field.value === value
                  return (
                    <button
                      key={value}
                      type="button"
                      aria-pressed={pressed}
                      onClick={() => field.onChange(value)}
                      onBlur={field.onBlur}
                      className={cn(
                        "h-12 cursor-pointer rounded-lg text-base font-semibold transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/40",
                        pressed
                          ? "border-2 border-primary bg-primary text-primary-foreground"
                          : "border border-input bg-card text-foreground hover:bg-muted"
                      )}
                    >
                      {value}
                    </button>
                  )
                })}
              </div>
              <FieldError id={errorId} className="mt-1.5" errors={[fieldState.error]} />
            </>
          )}
        />
        <Field className="mt-4 gap-1.5" data-invalid={!!errors.comment || undefined}>
          <FieldLabel htmlFor={commentId}>Комментарий студенту</FieldLabel>
          <Textarea
            id={commentId}
            rows={3}
            placeholder="Необязательно"
            className="h-[72px] min-h-[72px]"
            aria-invalid={!!errors.comment || undefined}
            {...form.register("comment")}
          />
          <FieldError errors={[errors.comment]} />
        </Field>
        {errors.root?.server && (
          <p role="alert" className="m-0 mt-3 text-[13px] text-danger">
            {errors.root.server.message}
          </p>
        )}
        <Button type="submit" className="mt-4 w-full" disabled={save.isPending}>
          {save.isPending && <Spinner aria-hidden="true" />}
          Сохранить оценку
        </Button>
        {submission.grade && (
          <p className="m-0 mt-2 text-center text-xs text-muted-foreground">
            Сохранено {formatDateTime(submission.grade.graded_at, timeZone)}
          </p>
        )}
      </form>
    </SectionCard>
  )
}
