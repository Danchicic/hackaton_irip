"use client";

import { Controller, useWatch, type UseFormReturn } from "react-hook-form";
import { cn } from "cn";

import { Field, FieldDescription, FieldError, FieldLabel } from "@/shared/ui/field";
import { Input } from "@/shared/ui/input";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";

import type { LockableField, SubmissionFormat, TeachingLoad } from "../api/draft-api";
import { FEEDBACK_MODE_LABELS, SUBMISSION_FORMAT_LABELS, type BasicsValues } from "../model/basics-schema";
import { MethodologyField } from "./methodology-field";
import { TemplateField } from "./template-field";

const FORMAT_HINTS: Record<SubmissionFormat, string> = {
  github: "Агент разворачивает репозиторий на виртуальной машине",
  archive: "Студент загружает проект с диска — агент запускает его на виртуальной машине",
  file: "Студент загружает работу одним файлом — агент работает с его содержимым",
};

const LOCKED_HINT = "Нельзя изменить: по работе уже есть сдачи";

type BasicsFieldsProps = {
  form: UseFormReturn<BasicsValues>;
  teachingLoad: TeachingLoad | undefined;
  /** `wizard` — экран 2 (подписи форматов, «14 страниц»); `edit` — экран 6а. */
  variant?: "wizard" | "edit";
  /** Поля, заблокированные из-за сдач (`locked_fields`, экран 6а). */
  lockedFields?: readonly LockableField[];
  idPrefix?: string;
};

/** Поля «Название», «Дисциплина», «Группа», «Дедлайн», «Формат сдачи», «Методичка». */
export function BasicsFields({
  form,
  teachingLoad,
  variant = "wizard",
  lockedFields = [],
  idPrefix = "w",
}: BasicsFieldsProps) {
  const { register, control, setValue, formState } = form;
  const { errors } = formState;
  const disciplineId = useWatch({ control, name: "discipline_id" });
  const submissionFormat = useWatch({ control, name: "submission_format" });
  const disciplines = teachingLoad?.disciplines ?? [];
  const groups = disciplines.find((d) => d.id === disciplineId)?.groups ?? [];
  const locked = (field: LockableField) => lockedFields.includes(field);
  const id = (name: string) => `${idPrefix}-${name}`;

  return (
    <>
      <Field data-invalid={Boolean(errors.title)} className="gap-1.5">
        <FieldLabel htmlFor={id("name")}>Название</FieldLabel>
        <Input
          id={id("name")}
          aria-invalid={Boolean(errors.title)}
          placeholder="Например: Лабораторная №3 · REST API сервиса заметок"
          {...register("title")}
        />
        <FieldError errors={[errors.title]} />
      </Field>

      <div
        className={cn(
          "grid gap-4",
          variant === "wizard"
            ? "grid-cols-[repeat(auto-fit,minmax(180px,1fr))]"
            : "grid-cols-[repeat(auto-fit,minmax(200px,1fr))]",
        )}
      >
        <Field data-invalid={Boolean(errors.discipline_id)} className="gap-1.5">
          <FieldLabel htmlFor={id("course")}>Дисциплина</FieldLabel>
          <NativeSelect
            id={id("course")}
            aria-invalid={Boolean(errors.discipline_id)}
            disabled={locked("discipline_id") || !teachingLoad}
            {...register("discipline_id", {
              onChange: (event: React.ChangeEvent<HTMLSelectElement>) => {
                const next = disciplines.find((d) => d.id === event.target.value);
                const current = form.getValues("group_id");
                if (!next?.groups.some((g) => g.id === current)) {
                  setValue("group_id", next?.groups.length === 1 ? next.groups[0].id : "", {
                    shouldValidate: formState.isSubmitted,
                  });
                }
              },
            })}
          >
            <NativeSelectOption value="" disabled>
              {teachingLoad ? "Выберите дисциплину" : "Загрузка…"}
            </NativeSelectOption>
            {disciplines.map((d) => (
              <NativeSelectOption key={d.id} value={d.id}>
                {d.name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
          {locked("discipline_id") && <FieldDescription>{LOCKED_HINT}</FieldDescription>}
          <FieldError errors={[errors.discipline_id]} />
        </Field>

        <Field data-invalid={Boolean(errors.group_id)} className="gap-1.5">
          <FieldLabel htmlFor={id("group")}>Группа</FieldLabel>
          <NativeSelect
            id={id("group")}
            aria-invalid={Boolean(errors.group_id)}
            disabled={locked("group_id") || !disciplineId}
            {...register("group_id")}
          >
            <NativeSelectOption value="" disabled>
              {disciplineId ? "Выберите группу" : "Сначала дисциплина"}
            </NativeSelectOption>
            {groups.map((g) => (
              <NativeSelectOption key={g.id} value={g.id}>
                {g.name}
              </NativeSelectOption>
            ))}
          </NativeSelect>
          {locked("group_id") && <FieldDescription>{LOCKED_HINT}</FieldDescription>}
          <FieldError errors={[errors.group_id]} />
        </Field>

        <Field data-invalid={Boolean(errors.deadline)} className="gap-1.5">
          <FieldLabel htmlFor={id("deadline")}>Дедлайн</FieldLabel>
          <Input
            id={id("deadline")}
            inputMode="numeric"
            placeholder="ДД.ММ.ГГГГ"
            autoComplete="off"
            aria-invalid={Boolean(errors.deadline)}
            title="Дата в формате ДД.ММ.ГГГГ, срок сдачи — 23:59 этого дня"
            {...register("deadline")}
          />
          <FieldError errors={[errors.deadline]} />
        </Field>
      </div>

      <Controller
        control={control}
        name="submission_format"
        render={({ field }) => (
          <div role="group" aria-labelledby={id("format")} className="flex flex-col gap-2">
            <span id={id("format")} className="text-[13px] font-medium">
              Формат сдачи
            </span>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(240px,1fr))] gap-3">
              {(["github", "archive", "file"] as const).map((format) => {
                const active = field.value === format;
                return (
                  <button
                    key={format}
                    type="button"
                    aria-pressed={active}
                    disabled={locked("submission_format")}
                    onClick={() => field.onChange(format)}
                    className={cn(
                      "cursor-pointer rounded-[12px] text-left text-sm text-foreground transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/40 disabled:cursor-not-allowed disabled:opacity-60",
                      variant === "wizard" ? "p-4" : "px-4 py-3.5 font-semibold",
                      active
                        ? "border-2 border-primary bg-primary-soft"
                        : "border border-input bg-card hover:bg-muted",
                    )}
                  >
                    {variant === "wizard" ? (
                      <>
                        <span className="block font-semibold">{SUBMISSION_FORMAT_LABELS[format]}</span>
                        <span className="mt-1 block text-[13px] text-muted-foreground">{FORMAT_HINTS[format]}</span>
                      </>
                    ) : (
                      SUBMISSION_FORMAT_LABELS[format]
                    )}
                  </button>
                );
              })}
            </div>
            {locked("submission_format") && (
              <span className="text-xs text-muted-foreground">{LOCKED_HINT}</span>
            )}
          </div>
        )}
      />

      <Controller
        control={control}
        name="feedback_mode"
        render={({ field }) => (
          <div role="radiogroup" aria-labelledby={id("feedback")} className="flex flex-col gap-2">
            <span id={id("feedback")} className="text-[13px] font-medium">
              Обратная связь студенту
            </span>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(240px,1fr))] gap-3">
              {(["manual", "auto"] as const).map((mode) => {
                const active = field.value === mode;
                return (
                  <button
                    key={mode}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => field.onChange(mode)}
                    className={cn(
                      "cursor-pointer rounded-[12px] p-4 text-left text-sm text-foreground transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/40",
                      active
                        ? "border-2 border-primary bg-primary-soft"
                        : "border border-input bg-card hover:bg-muted",
                    )}
                  >
                    <span className="block font-semibold">{FEEDBACK_MODE_LABELS[mode].title}</span>
                    <span className="mt-1 block text-[13px] text-muted-foreground">
                      {FEEDBACK_MODE_LABELS[mode].hint}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}
      />

      <Controller
        control={control}
        name="methodology"
        render={({ field, fieldState }) => (
          <MethodologyField
            value={field.value}
            onChange={field.onChange}
            variant={variant}
            invalidMessage={fieldState.error?.message}
          />
        )}
      />

      {submissionFormat !== "file" && (
        <Controller
          control={control}
          name="template"
          render={({ field, fieldState }) => (
            <TemplateField value={field.value} onChange={field.onChange} invalidMessage={fieldState.error?.message} />
          )}
        />
      )}
    </>
  );
}
