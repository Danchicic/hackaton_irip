"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useFieldArray, useForm, useWatch, type UseFormReturn } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2Icon, WandSparklesIcon } from "lucide-react";
import { toast } from "sonner";

import {
  BASICS_FIELDS,
  BasicsFields,
  ClosedOptions,
  DRAFT_ERROR_MESSAGES,
  refreshAfterDraftClosed,
  teachingLoadQuery,
  useQuestionGeneration,
  type AssignmentDraft,
  type BasicsValues,
  type QuestionKind,
} from "@/features/assignment-draft";
import { ApiError, getErrorMessage } from "@/shared/api";
import { routes } from "@/shared/config";
import { applyApiErrors, useSubmitLock } from "@/shared/lib/form";
import { formatCount, WORDS } from "@/shared/lib/plural";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { FieldError } from "@/shared/ui/field";
import { Input } from "@/shared/ui/input";
import { Eyebrow, PageContainer, PageHeader, SectionTitle } from "@/shared/ui/page";
import { Spinner } from "@/shared/ui/spinner";
import { ErrorState, LoadingState } from "@/shared/ui/states";
import { Switch } from "@/shared/ui/switch";

import { discardDraft, editDraftQuery, saveAndPublish } from "../api/edit-draft";
import {
  draftToEdit,
  editSchema,
  editToReplace,
  errorFieldMap,
  toClosedRow,
  toOpenRow,
  type EditValues,
} from "../model/edit-schema";

const POOL_HINT = {
  on: "Студенты видят открытые вопросы вместе с заданием.",
  off: "Студенты узнают вопросы только после сдачи работы.",
};

/** «Лабораторная №3 · REST API…» → «Лабораторная №3» для хлебных крошек. */
const shortTitle = (title: string) => title.split(" · ")[0] || title;

/**
 * Экран 6а: редактирование опубликованной работы.
 * Открытие — `POST /draft`, «Сохранить изменения» — `PUT /draft` с `publish: true`,
 * «Отмена» — `DELETE /draft`. Поля из `locked_fields` заблокированы.
 */
export function TeacherAssignmentEditPage({ id }: { id: string }) {
  // после сохранения или отмены черновика нет: запрос больше не должен его пересоздавать
  const [leaving, setLeaving] = useState(false);
  const draft = useQuery({ ...editDraftQuery(id), enabled: !leaving });

  const title = draft.data ? shortTitle(draft.data.title) : "Работа";
  const header = (
    <PageHeader
      title="Редактирование работы"
      breadcrumbs={[
        { label: "Работы", href: routes.teacher.home() },
        { label: title, href: routes.teacher.assignment(id) },
        { label: "Редактирование" },
      ]}
    />
  );

  return (
    <PageContainer width="medium">
      {header}
      {draft.isPending ? (
        <LoadingState label="Открываем работу для правки…" />
      ) : draft.isError ? (
        <ErrorState
          error={draft.error}
          title="Не удалось открыть работу для редактирования"
          onRetry={() => void draft.refetch()}
        />
      ) : (
        <EditForm draft={draft.data} onLeave={() => setLeaving(true)} />
      )}
    </PageContainer>
  );
}

function EditForm({ draft, onLeave }: { draft: AssignmentDraft; onLeave: () => void }) {
  const id = draft.assignment_id;
  const router = useRouter();
  const queryClient = useQueryClient();
  const teachingLoad = useQuery(teachingLoadQuery());
  const generation = useQuestionGeneration(id, draft.chat_id);
  const form = useForm<EditValues>({ resolver: zodResolver(editSchema), defaultValues: draftToEdit(draft) });
  const requirements = useFieldArray({ control: form.control, name: "requirements", keyName: "key" });
  const openQs = useFieldArray({ control: form.control, name: "open_questions", keyName: "key" });
  const closedQs = useFieldArray({ control: form.control, name: "closed_questions", keyName: "key" });
  const pool = useWatch({ control: form.control, name: "open_pool_visible" });
  const { errors, isSubmitting } = form.formState;

  // Вопросы, которые агент дописал в черновик («Сгенерировать ещё»), добавляются в форму.
  // Удалённые вручную не возвращаются: их id остаются в списке известных.
  const known = useRef(new Set(draft.questions.map((q) => q.id)));
  const { append: appendOpen } = openQs;
  const { append: appendClosed } = closedQs;
  useEffect(() => {
    const fresh = draft.questions.filter((q) => !known.current.has(q.id));
    if (!fresh.length) return;
    fresh.forEach((q) => known.current.add(q.id));
    const open = fresh.filter((q) => q.kind === "open").map(toOpenRow);
    const closed = fresh.filter((q) => q.kind === "closed").map(toClosedRow);
    if (open.length) appendOpen(open, { shouldFocus: false });
    if (closed.length) appendClosed(closed, { shouldFocus: false });
  }, [draft.questions, appendOpen, appendClosed]);

  const leaveTo = (href: string) => {
    onLeave();
    refreshAfterDraftClosed(queryClient, id);
    router.push(href);
  };

  const lock = useSubmitLock();
  // повторное нажатие до перерисовки не отправляет форму второй раз (скрытый дубль)
  const onSubmit = lock(form.handleSubmit(async (values) => {
    try {
      await saveAndPublish(id, editToReplace(values, true));
      toast.success("Изменения опубликованы");
      leaveTo(routes.teacher.assignment(id));
    } catch (error) {
      const keys = error instanceof ApiError ? Object.keys(error.fieldErrors) : [];
      applyApiErrors(error, form.setError, {
        fields: BASICS_FIELDS,
        fieldMap: errorFieldMap(values, keys),
        messages: DRAFT_ERROR_MESSAGES,
      });
    }
  }));

  const cancel = useMutation({
    mutationFn: () => discardDraft(id),
    onSuccess: () => leaveTo(routes.teacher.assignment(id)),
    onError: (error) => toast.error(getErrorMessage(error, DRAFT_ERROR_MESSAGES)),
  });

  const generateButton = (kind: QuestionKind) => {
    const pending = generation.pendingKind === kind;
    return (
      <Button
        type="button"
        variant="dashed"
        disabled={!generation.ready || generation.pendingKind !== null}
        onClick={() => generation.generate(kind)}
      >
        {pending ? (
          <Spinner data-icon="inline-start" aria-hidden="true" />
        ) : (
          <WandSparklesIcon data-icon="inline-start" aria-hidden="true" />
        )}
        {pending ? "Генерируем…" : "Сгенерировать ещё"}
      </Button>
    );
  };

  const serverError = errors.root?.server?.message;

  return (
    <form noValidate onSubmit={onSubmit} className="flex flex-col gap-6">
      <section className="flex flex-col gap-5 rounded-xl border border-border bg-card p-5 sm:p-6">
        <SectionTitle size="lg">Основное</SectionTitle>
        <BasicsFields
          // EditValues расширяет BasicsValues теми же именами полей; RHF не выводит это сам (инвариантность UseFormReturn)
          form={form as unknown as UseFormReturn<BasicsValues>}
          teachingLoad={teachingLoad.data}
          variant="edit"
          lockedFields={draft.locked_fields}
          idPrefix="e"
        />
      </section>

      <section className="flex flex-col gap-5 rounded-xl border border-border bg-card p-5 sm:p-6">
        <div className="flex items-baseline justify-between gap-3">
          <SectionTitle size="lg">Требования</SectionTitle>
          <span className="text-[13px] text-muted-foreground">
            {formatCount(requirements.fields.length, WORDS.item)}
          </span>
        </div>
        <div className="flex flex-col gap-2">
          {requirements.fields.map((field, index) => (
            <EditableRow
              key={field.key}
              n={index + 1}
              label={`Требование ${index + 1}`}
              placeholder="Формулировка требования"
              error={errors.requirements?.[index]?.text?.message}
              inputProps={form.register(`requirements.${index}.text`)}
              onRemove={() => requirements.remove(index)}
              removeLabel={`Удалить: требование ${index + 1}`}
            />
          ))}
        </div>
        <Button
          type="button"
          variant="dashed"
          onClick={() => requirements.append({ id: null, text: "", check_hint: null })}
        >
          Добавить требование
        </Button>
      </section>

      <section className="flex flex-col gap-5 rounded-xl border border-border bg-card p-5 sm:p-6">
        <SectionTitle size="lg">Вопросы</SectionTitle>
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 rounded-[12px] bg-muted px-4 py-3.5">
          <div className="min-w-0 flex-[1_1_280px]">
            <div id="e-pool" className="font-semibold">
              Показывать студентам открытый пул вопросов
            </div>
            <div className="mt-0.5 text-[13px] text-muted-foreground">{pool ? POOL_HINT.on : POOL_HINT.off}</div>
          </div>
          <Switch
            aria-labelledby="e-pool"
            checked={pool}
            onCheckedChange={(checked) => form.setValue("open_pool_visible", checked, { shouldDirty: true })}
          />
        </div>

        <Eyebrow>Открытые</Eyebrow>
        <div className="flex flex-col gap-2">
          {openQs.fields.map((field, index) => (
            <EditableRow
              key={field.key}
              n={index + 1}
              label={`Вопрос ${index + 1}`}
              placeholder="Текст вопроса"
              error={errors.open_questions?.[index]?.text?.message}
              inputProps={form.register(`open_questions.${index}.text`)}
              onRemove={() => openQs.remove(index)}
              removeLabel={`Удалить: вопрос ${index + 1}`}
            />
          ))}
          {openQs.fields.length === 0 && <p className="m-0 text-muted-foreground">Открытых вопросов нет</p>}
        </div>
        {generateButton("open")}

        <Eyebrow className="mt-2">Закрытые</Eyebrow>
        <div className="flex flex-col">
          {closedQs.fields.map((field, index) => (
            <div key={field.key} className="flex items-center gap-2 border-b border-border-subtle py-2">
              <span className="w-5 flex-none text-[13px] text-muted-foreground">{index + 1}</span>
              <div className="min-w-0 flex-1 break-words">
                <div>{field.text}</div>
                <ClosedOptions options={field.options} correct={field.correct_option} variant="summary" />
              </div>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="text-muted-foreground hover:bg-muted hover:text-danger"
                aria-label={`Удалить закрытый вопрос ${index + 1}`}
                onClick={() => closedQs.remove(index)}
              >
                <Trash2Icon aria-hidden="true" />
              </Button>
            </div>
          ))}
          {closedQs.fields.length === 0 && <p className="m-0 text-muted-foreground">Закрытых вопросов нет</p>}
        </div>
        {generateButton("closed")}
        <span role="status" className="sr-only">
          {generation.pendingKind ? "Генерируем вопросы" : ""}
        </span>
      </section>

      {serverError && (
        <Alert variant="destructive">
          <AlertDescription>{serverError}</AlertDescription>
        </Alert>
      )}

      <div className="flex flex-wrap justify-between gap-3">
        <Button type="button" variant="outline" disabled={cancel.isPending || isSubmitting} onClick={() => cancel.mutate()}>
          {cancel.isPending && <Spinner data-icon="inline-start" aria-hidden="true" />}
          Отмена
        </Button>
        <Button type="submit" disabled={isSubmitting || cancel.isPending}>
          {isSubmitting && <Spinner data-icon="inline-start" aria-hidden="true" />}
          Сохранить изменения
        </Button>
      </div>
    </form>
  );
}

function EditableRow({
  n,
  label,
  placeholder,
  error,
  inputProps,
  onRemove,
  removeLabel,
}: {
  n: number;
  label: string;
  placeholder: string;
  error?: string;
  inputProps: React.ComponentProps<"input">;
  onRemove: () => void;
  removeLabel: string;
}) {
  return (
    <div>
      <div className="flex items-center gap-2">
        <span className="w-5 flex-none text-[13px] text-muted-foreground">{n}</span>
        <Input aria-label={label} placeholder={placeholder} aria-invalid={Boolean(error)} {...inputProps} />
        <Button
          type="button"
          variant="ghost"
          size="icon"
          className="text-muted-foreground hover:bg-muted hover:text-danger"
          aria-label={removeLabel}
          onClick={onRemove}
        >
          <Trash2Icon aria-hidden="true" />
        </Button>
      </div>
      {error && <FieldError className="mt-1 ml-7">{error}</FieldError>}
    </div>
  );
}
