"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import {
  DRAFT_ERROR_MESSAGES,
  refreshAfterDraftClosed,
  SUBMISSION_FORMAT_LABELS,
  type AssignmentDraft,
} from "@/features/assignment-draft";
import { apiPost, getErrorMessage } from "@/shared/api";
import { useTimeZone } from "@/shared/auth";
import { routes } from "@/shared/config";
import { formatFullDate } from "@/shared/lib/date";
import { formatCount, WORDS } from "@/shared/lib/plural";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Eyebrow, SectionTitle } from "@/shared/ui/page";
import { Spinner } from "@/shared/ui/spinner";

import { wizardHref } from "../model/wizard-steps";

function EditLink({ href, label }: { href: string; label: string }) {
  return (
    <Link href={href} aria-label={label} className="inline-flex min-h-11 items-center font-medium no-underline">
      Изменить
    </Link>
  );
}

/** Шаг 4 «Проверка» (экран 5): итоговая конфигурация и «Опубликовать студентам». */
export function ReviewStep({ draft }: { draft: AssignmentDraft }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const timeZone = useTimeZone();
  const id = draft.assignment_id;
  const open = draft.questions.filter((q) => q.kind === "open");
  const closed = draft.questions.filter((q) => q.kind === "closed");

  const publish = useMutation({
    mutationFn: () => apiPost("/api/teacher/assignments/{assignment_id}/publish", { path: { assignment_id: id } }),
    onSuccess: () => {
      refreshAfterDraftClosed(queryClient, id);
      toast.success("Работа опубликована");
      router.push(routes.teacher.assignment(id));
    },
  });

  const facts: [string, string][] = [
    ["Дисциплина", draft.discipline.name],
    ["Группа", `${draft.group.name} · ${formatCount(draft.group.students_count, WORDS.student)}`],
    ["Дедлайн", formatFullDate(draft.deadline_at, timeZone)],
    ["Формат сдачи", SUBMISSION_FORMAT_LABELS[draft.submission_format]],
    ["Открытый пул вопросов", draft.open_pool_visible ? "Показан студентам" : "Скрыт от студентов"],
  ];

  return (
    <>
      <section className="rounded-xl border border-border bg-card p-6">
        <SectionTitle size="lg" className="break-words">
          {draft.title}
        </SectionTitle>
        <dl className="m-0 mt-4 grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-4">
          {facts.map(([term, value]) => (
            <div key={term}>
              <dt className="text-xs text-muted-foreground">{term}</dt>
              <dd className="m-0 mt-0.5 font-medium">{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(340px,100%),1fr))] items-start gap-6">
        <section className="rounded-xl border border-border bg-card px-6 pt-5 pb-3">
          <div className="flex items-center justify-between gap-3">
            <SectionTitle>Финальные требования · {draft.requirements.length}</SectionTitle>
            <EditLink href={wizardHref(2, id)} label="Изменить требования" />
          </div>
          {draft.requirements.length ? (
            <ol className="m-0 flex list-none flex-col p-0">
              {draft.requirements.map((r, index) => (
                <li key={r.id} className="flex gap-3 border-b border-border-subtle py-2.5 last:border-b-0">
                  <span className="w-4 flex-none text-[13px] text-muted-foreground">{index + 1}</span>
                  <span className="min-w-0 break-words">{r.text}</span>
                </li>
              ))}
            </ol>
          ) : (
            <p className="mt-1 mb-3 text-warning">Нет ни одного требования — добавьте хотя бы одно.</p>
          )}
        </section>

        <section className="rounded-xl border border-border bg-card px-6 pt-5 pb-3">
          <div className="flex items-center justify-between gap-3">
            <SectionTitle>Финальные вопросы · {draft.questions.length}</SectionTitle>
            <EditLink href={wizardHref(3, id)} label="Изменить вопросы" />
          </div>
          {[
            { title: "Открытые", items: open },
            { title: "Закрытые", items: closed },
          ].map((group, i) => (
            <div key={group.title}>
              <Eyebrow className={i === 0 ? "mt-1" : "mt-4"}>
                {group.title} · {group.items.length}
              </Eyebrow>
              {group.items.length ? (
                <ol className="m-0 mt-1 flex list-none flex-col p-0">
                  {group.items.map((q) => (
                    <li key={q.id} className="border-b border-border-subtle py-2 break-words last:border-b-0">
                      {q.text}
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="my-2 text-muted-foreground">Нет вопросов</p>
              )}
            </div>
          ))}
        </section>
      </div>

      {publish.isError && (
        <Alert variant="destructive">
          <AlertDescription>{getErrorMessage(publish.error, DRAFT_ERROR_MESSAGES)}</AlertDescription>
        </Alert>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button variant="outline" asChild>
          <Link href={wizardHref(3, id)} className="text-foreground no-underline">
            Назад
          </Link>
        </Button>
        <Button disabled={publish.isPending} onClick={() => publish.mutate()}>
          {publish.isPending && <Spinner data-icon="inline-start" aria-hidden="true" />}
          Опубликовать студентам
        </Button>
      </div>
    </>
  );
}
