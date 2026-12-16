"use client";

import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { PlusIcon, Trash2Icon } from "lucide-react";
import { z } from "zod";

import { applyApiErrors, useSubmitLock } from "@/shared/lib/form";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/shared/ui/dialog";
import { Field, FieldError, FieldGroup, FieldLabel } from "@/shared/ui/field";
import { Input } from "@/shared/ui/input";
import { Spinner } from "@/shared/ui/spinner";
import { Textarea } from "@/shared/ui/textarea";

import type { Question, QuestionKind } from "../api/draft-api";
import { DRAFT_ERROR_MESSAGES } from "../model/basics-schema";

const MAX_OPTIONS = 6;

const questionSchema = z
  .object({
    kind: z.enum(["open", "closed"]),
    text: z.string().trim().min(1, "Введите текст вопроса").max(1000, "Не длиннее 1000 символов"),
    reference_answer: z.string().trim().max(2000, "Не длиннее 2000 символов"),
    options: z.array(z.object({ value: z.string().trim().max(300, "Не длиннее 300 символов") })),
    correct_option: z.number().int().nullable(),
  })
  .superRefine((v, ctx) => {
    if (v.kind !== "closed") return;
    const filled = v.options.filter((o) => o.value.length > 0);
    if (filled.length < 2) {
      ctx.addIssue({ code: "custom", path: ["options"], message: "Нужно минимум два варианта ответа" });
    }
    v.options.forEach((o, i) => {
      if (!o.value) ctx.addIssue({ code: "custom", path: ["options", i, "value"], message: "Заполните вариант" });
    });
    if (v.correct_option === null || !v.options[v.correct_option]) {
      ctx.addIssue({ code: "custom", path: ["correct_option"], message: "Отметьте верный вариант" });
    }
  });

type QuestionValues = z.infer<typeof questionSchema>;

export type QuestionPayload = {
  text: string;
  reference_answer: string | null;
  options: string[] | null;
  correct_option: number | null;
};

type QuestionDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  kind: QuestionKind;
  /** Правка существующего вопроса. */
  initial?: Question;
  onSubmit: (values: QuestionPayload) => Promise<unknown>;
};

/** Добавление и правка вопроса к защите (шаг «Вопросы» мастера). */
export function QuestionDialog({ open, onOpenChange, ...props }: QuestionDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent showCloseButton={false} className="max-h-[calc(100dvh-2rem)] overflow-y-auto">
        {open && <QuestionForm onClose={() => onOpenChange(false)} {...props} />}
      </DialogContent>
    </Dialog>
  );
}

function QuestionForm({
  kind,
  initial,
  onSubmit,
  onClose,
}: Omit<QuestionDialogProps, "open" | "onOpenChange"> & { onClose: () => void }) {
  const form = useForm<QuestionValues>({
    resolver: zodResolver(questionSchema),
    defaultValues: {
      kind,
      text: initial?.text ?? "",
      reference_answer: initial?.reference_answer ?? "",
      options: (initial?.options ?? (kind === "closed" ? ["", "", ""] : [])).map((value) => ({ value })),
      correct_option: initial?.correct_option ?? null,
    },
  });
  const options = useFieldArray({ control: form.control, name: "options" });
  const correct = useWatch({ control: form.control, name: "correct_option" });
  const { errors, isSubmitting } = form.formState;
  const closed = kind === "closed";

  const removeOption = (index: number) => {
    options.remove(index);
    if (correct === index) form.setValue("correct_option", null);
    else if (correct !== null && correct > index) form.setValue("correct_option", correct - 1);
  };

  const lock = useSubmitLock();
  // повторное нажатие до перерисовки не отправляет форму второй раз (скрытый дубль)
  const submit = lock(form.handleSubmit(async (values) => {
    try {
      await onSubmit({
        text: values.text,
        reference_answer: closed ? null : values.reference_answer || null,
        options: closed ? values.options.map((o) => o.value) : null,
        correct_option: closed ? values.correct_option : null,
      });
      onClose();
    } catch (error) {
      applyApiErrors(error, form.setError, {
        fields: ["text", "reference_answer", "options", "correct_option"],
        messages: DRAFT_ERROR_MESSAGES,
      });
    }
  }));

  const title = `${initial ? "Изменить" : "Новый"} ${closed ? "закрытый" : "открытый"} вопрос`;

  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-5">
      <DialogHeader className="gap-1">
        <DialogTitle>{title}</DialogTitle>
        <DialogDescription>
          {closed
            ? "Студент выбирает один вариант. Верный ответ студенты не видят."
            : "Эталонный ответ видит только преподаватель."}
        </DialogDescription>
      </DialogHeader>
      <FieldGroup>
        <Field data-invalid={Boolean(errors.text)} className="gap-1.5">
          <FieldLabel htmlFor="q-text">Вопрос</FieldLabel>
          <Textarea id="q-text" rows={2} aria-invalid={Boolean(errors.text)} {...form.register("text")} />
          <FieldError errors={[errors.text]} />
        </Field>

        {closed ? (
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1.5 text-[13px] font-medium">Варианты ответа · отметьте верный</legend>
            {options.fields.map((option, index) => (
              <div key={option.id} className="flex items-center gap-2">
                <input
                  type="radio"
                  name="correct_option"
                  aria-label={`Верный ответ: вариант ${index + 1}`}
                  checked={correct === index}
                  onChange={() => form.setValue("correct_option", index, { shouldValidate: form.formState.isSubmitted })}
                  className="size-[18px] flex-none accent-primary"
                />
                <Input
                  aria-label={`Вариант ${index + 1}`}
                  aria-invalid={Boolean(errors.options?.[index]?.value)}
                  {...form.register(`options.${index}.value`)}
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="text-muted-foreground"
                  aria-label={`Удалить вариант ${index + 1}`}
                  disabled={options.fields.length <= 2}
                  onClick={() => removeOption(index)}
                >
                  <Trash2Icon aria-hidden="true" />
                </Button>
              </div>
            ))}
            <FieldError>{errors.options?.root?.message ?? errors.options?.message}</FieldError>
            <FieldError errors={[errors.correct_option]} />
            {options.fields.length < MAX_OPTIONS && (
              <Button type="button" variant="dashed" onClick={() => options.append({ value: "" })}>
                <PlusIcon data-icon="inline-start" aria-hidden="true" />
                Добавить вариант
              </Button>
            )}
          </fieldset>
        ) : (
          <Field data-invalid={Boolean(errors.reference_answer)} className="gap-1.5">
            <FieldLabel htmlFor="q-answer" className="gap-1">
              Эталонный ответ <span className="font-normal text-muted-foreground">— необязательно</span>
            </FieldLabel>
            <Textarea
              id="q-answer"
              rows={3}
              aria-invalid={Boolean(errors.reference_answer)}
              {...form.register("reference_answer")}
            />
            <FieldError errors={[errors.reference_answer]} />
          </Field>
        )}

        {errors.root?.server && (
          <Alert variant="destructive">
            <AlertDescription>{errors.root.server.message}</AlertDescription>
          </Alert>
        )}
      </FieldGroup>
      <DialogFooter>
        <DialogClose asChild>
          <Button type="button" variant="outline">
            Отмена
          </Button>
        </DialogClose>
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting && <Spinner data-icon="inline-start" aria-hidden="true" />}
          {initial ? "Сохранить" : "Добавить"}
        </Button>
      </DialogFooter>
    </form>
  );
}
