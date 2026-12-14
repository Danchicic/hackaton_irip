"use client";

import { useState } from "react";
import { PlusIcon, WandSparklesIcon } from "lucide-react";
import { toast } from "sonner";

import {
  ClosedOptions,
  DRAFT_ERROR_MESSAGES,
  QuestionDialog,
  useDraftMutations,
  useQuestionGeneration,
  type AssignmentDraft,
  type Question,
  type QuestionKind,
} from "@/features/assignment-draft";
import { getErrorMessage } from "@/shared/api";
import { Button } from "@/shared/ui/button";
import { SectionCard } from "@/shared/ui/section-card";
import { Spinner } from "@/shared/ui/spinner";
import { Switch } from "@/shared/ui/switch";

import { ItemMenu } from "./item-menu";

type DialogState = { kind: QuestionKind; question?: Question } | null;

const POOL_HINT = {
  on: "Студенты увидят открытые вопросы вместе с заданием и смогут подготовиться.",
  off: "Студенты узнают вопросы только после сдачи работы.",
};

/** Шаг 3 «Вопросы» (экран 4): видимость открытого пула, открытые и закрытые вопросы. */
export function QuestionsEditor({ draft }: { draft: AssignmentDraft }) {
  const id = draft.assignment_id;
  const m = useDraftMutations(id);
  const generation = useQuestionGeneration(id, draft.chat_id);
  const [dialog, setDialog] = useState<DialogState>(null);
  const fail = (error: unknown) => toast.error(getErrorMessage(error, DRAFT_ERROR_MESSAGES));

  const pool = m.patchDraft.isPending
    ? (m.patchDraft.variables.open_pool_visible ?? draft.open_pool_visible)
    : draft.open_pool_visible;

  const byKind = (kind: QuestionKind) => draft.questions.filter((q) => q.kind === kind);

  const list = (kind: QuestionKind) => {
    const items = byKind(kind);
    const pending = generation.pendingKind === kind;
    return (
      <SectionCard
        title={kind === "open" ? "Открытые вопросы" : "Закрытые вопросы"}
        aside={kind === "open" ? (pool ? "видны студентам" : "скрыты от студентов") : "студенты не видят заранее"}
      >
        {items.length ? (
          <ol className="m-0 mt-3 flex list-none flex-col p-0">
            {items.map((q, index) => (
              <li key={q.id} className="flex gap-3 border-b border-border-subtle py-3 last:border-b-0">
                <span className="w-4 flex-none text-[13px] text-muted-foreground">{index + 1}</span>
                <div className="min-w-0 flex-1 break-words">
                  <div>{q.text}</div>
                  {kind === "closed" && <ClosedOptions options={q.options} correct={q.correct_option} />}
                </div>
                <ItemMenu
                  label={`Действия: ${kind === "open" ? "открытый" : "закрытый"} вопрос ${index + 1}`}
                  onEdit={() => setDialog({ kind, question: q })}
                  onDelete={() => m.deleteQuestion.mutate(q.id, { onError: fail })}
                />
              </li>
            ))}
          </ol>
        ) : (
          <p className="mt-3 mb-0 text-muted-foreground">
            Вопросов пока нет — сгенерируйте их по методичке и требованиям или добавьте вручную.
          </p>
        )}
        <div className="mt-3 flex gap-2">
          <Button
            type="button"
            variant="dashed"
            className="flex-1"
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
          <Button
            type="button"
            variant="dashed"
            size="icon"
            className="w-11 flex-none"
            aria-label={kind === "open" ? "Добавить открытый вопрос вручную" : "Добавить закрытый вопрос вручную"}
            title="Добавить вручную"
            onClick={() => setDialog({ kind })}
          >
            <PlusIcon aria-hidden="true" />
          </Button>
        </div>
        <span role="status" className="sr-only">
          {pending ? "Генерируем вопросы" : ""}
        </span>
      </SectionCard>
    );
  };

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border bg-card px-6 py-5">
        <div className="min-w-0 flex-[1_1_320px]">
          <div id="pool-label" className="text-base font-semibold">
            Показывать студентам открытый пул вопросов
          </div>
          <div className="mt-1 text-muted-foreground">{pool ? POOL_HINT.on : POOL_HINT.off}</div>
        </div>
        <Switch
          aria-labelledby="pool-label"
          checked={pool}
          onCheckedChange={(checked) => m.patchDraft.mutate({ open_pool_visible: checked }, { onError: fail })}
        />
      </div>

      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(340px,100%),1fr))] items-start gap-6">
        {list("open")}
        {list("closed")}
      </div>

      <QuestionDialog
        open={dialog !== null}
        onOpenChange={(open) => !open && setDialog(null)}
        kind={dialog?.kind ?? "open"}
        initial={dialog?.question}
        onSubmit={(values) =>
          dialog?.question
            ? m.updateQuestion.mutateAsync({ qid: dialog.question.id, body: values })
            : m.addQuestion.mutateAsync({ kind: dialog?.kind ?? "open", ...values })
        }
      />
    </>
  );
}
