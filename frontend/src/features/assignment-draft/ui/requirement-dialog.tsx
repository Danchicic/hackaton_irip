"use client";

import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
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

import { DRAFT_ERROR_MESSAGES } from "../model/basics-schema";

const requirementSchema = z.object({
  text: z.string().trim().min(1, "Введите формулировку").max(1000, "Не длиннее 1000 символов"),
  check_hint: z.string().trim().max(1000, "Не длиннее 1000 символов"),
});

export type RequirementValues = z.infer<typeof requirementSchema>;

const ORDINALS = [
  "первым", "вторым", "третьим", "четвёртым", "пятым", "шестым", "седьмым", "восьмым", "девятым", "десятым",
  "одиннадцатым", "двенадцатым", "тринадцатым", "четырнадцатым", "пятнадцатым", "шестнадцатым",
  "семнадцатым", "восемнадцатым", "девятнадцатым", "двадцатым",
];

/** «седьмым пунктом» для подзаголовка диалога 3а. */
export function ordinalPosition(n: number): string {
  return `${ORDINALS[n - 1] ?? `${n}-м`} пунктом`;
}

type RequirementDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Номер, под которым появится новое требование. */
  position: number;
  /** Правка существующего требования: начальные значения. */
  initial?: { text: string; check_hint: string | null };
  onSubmit: (values: { text: string; check_hint: string | null }) => Promise<unknown>;
};

/** Экран 3а: «Новое требование» (и правка требования тем же диалогом). */
export function RequirementDialog({ open, onOpenChange, ...props }: RequirementDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent showCloseButton={false} className="sm:top-[240px] sm:translate-y-0">
        {/* форма монтируется заново при каждом открытии */}
        {open && <RequirementForm onClose={() => onOpenChange(false)} {...props} />}
      </DialogContent>
    </Dialog>
  );
}

function RequirementForm({
  position,
  initial,
  onSubmit,
  onClose,
}: Omit<RequirementDialogProps, "open" | "onOpenChange"> & { onClose: () => void }) {
  const form = useForm<RequirementValues>({
    resolver: zodResolver(requirementSchema),
    defaultValues: { text: initial?.text ?? "", check_hint: initial?.check_hint ?? "" },
  });
  const { errors, isSubmitting } = form.formState;
  const editing = Boolean(initial);

  const lock = useSubmitLock();
  // повторное нажатие до перерисовки не отправляет форму второй раз (скрытый дубль)
  const submit = lock(form.handleSubmit(async (values) => {
    try {
      await onSubmit({ text: values.text, check_hint: values.check_hint || null });
      onClose();
    } catch (error) {
      applyApiErrors(error, form.setError, { fields: ["text", "check_hint"], messages: DRAFT_ERROR_MESSAGES });
    }
  }));

  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-5">
      <DialogHeader className="gap-1">
        <DialogTitle>{editing ? "Изменить требование" : "Новое требование"}</DialogTitle>
        <DialogDescription>
          {editing ? `Пункт ${position} в списке требований.` : `Появится в списке ${ordinalPosition(position)}.`}
        </DialogDescription>
      </DialogHeader>
      <FieldGroup>
        <Field data-invalid={Boolean(errors.text)} className="gap-1.5">
          <FieldLabel htmlFor="req-text">Формулировка</FieldLabel>
          <Textarea
            id="req-text"
            rows={3}
            placeholder="Например: все эндпоинты описаны в OpenAPI"
            aria-invalid={Boolean(errors.text)}
            {...form.register("text")}
          />
          <FieldError errors={[errors.text]} />
        </Field>
        <Field data-invalid={Boolean(errors.check_hint)} className="gap-1.5">
          <FieldLabel htmlFor="req-check" className="gap-1">
            Как проверять <span className="font-normal text-muted-foreground">— необязательно</span>
          </FieldLabel>
          <Input
            id="req-check"
            placeholder="Подсказка агенту: что считать выполнением"
            aria-invalid={Boolean(errors.check_hint)}
            {...form.register("check_hint")}
          />
          <FieldError errors={[errors.check_hint]} />
        </Field>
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
          {editing ? "Сохранить" : "Добавить"}
        </Button>
      </DialogFooter>
    </form>
  );
}
