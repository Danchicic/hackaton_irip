"use client";

import { useState } from "react";
import { toast } from "sonner";

import {
  DRAFT_ERROR_MESSAGES,
  RequirementDialog,
  useDraftMutations,
  type AssignmentDraft,
  type Requirement,
} from "@/features/assignment-draft";
import { getErrorMessage } from "@/shared/api";
import { formatCount, WORDS } from "@/shared/lib/plural";
import { Button } from "@/shared/ui/button";
import { SectionCard } from "@/shared/ui/section-card";

import { ItemMenu } from "./item-menu";

type DialogState = { mode: "add" } | { mode: "edit"; requirement: Requirement; position: number } | null;

const SOURCE_LABELS: Record<Requirement["sources"][number]["kind"], string> = {
  methodology: "Методичка",
  memory: "Память",
  chat: "Чат",
  manual: "Вручную",
  profile: "Ваш подход",
};

/** Источник требования: «Методичка · Раздел 2», «Память». */
function sourceText(requirement: Requirement): string | null {
  const parts = requirement.sources.map((s) => s.label || SOURCE_LABELS[s.kind]);
  return parts.length ? [...new Set(parts)].join(" · ") : null;
}

/**
 * Список требований шага 2 (экраны 3, 3а): правка, удаление и порядок — через меню пункта,
 * «Добавить требование» — диалог 3а. Каждое действие сразу пишется в черновик.
 */
export function RequirementsEditor({ draft }: { draft: AssignmentDraft }) {
  const id = draft.assignment_id;
  const m = useDraftMutations(id);
  const [dialog, setDialog] = useState<DialogState>(null);
  const items = draft.requirements;

  const fail = (error: unknown) => toast.error(getErrorMessage(error, DRAFT_ERROR_MESSAGES));

  const move = (index: number, delta: -1 | 1) => {
    const ids = items.map((r) => r.id);
    const [moved] = ids.splice(index, 1);
    ids.splice(index + delta, 0, moved);
    m.reorderRequirements.mutate(ids, { onError: fail });
  };

  return (
    <SectionCard
      aria-label="Требования"
      title="Требования"
      aside={formatCount(items.length, WORDS.item)}
      className="min-w-0 flex-[1_1_428px]"
    >
      {items.length ? (
        <ol className="m-0 mt-4 flex list-none flex-col p-0">
          {items.map((req, index) => {
            const source = sourceText(req);
            return (
              <li key={req.id} className="flex gap-3 border-b border-border-subtle py-3 last:border-b-0">
                <span className="w-4 flex-none text-[13px] text-muted-foreground">{index + 1}</span>
                <div className="min-w-0 flex-1">
                  <div className="break-words">{req.text}</div>
                  {req.check_hint && (
                    <div className="mt-0.5 text-xs text-muted-foreground">Как проверять: {req.check_hint}</div>
                  )}
                  {source && <div className="mt-0.5 text-xs text-muted-foreground">Источник: {source}</div>}
                </div>
                <ItemMenu
                  label={`Действия: требование ${index + 1}`}
                  onEdit={() => setDialog({ mode: "edit", requirement: req, position: index + 1 })}
                  onMoveUp={index > 0 ? () => move(index, -1) : undefined}
                  onMoveDown={index < items.length - 1 ? () => move(index, 1) : undefined}
                  onDelete={() =>
                    m.deleteRequirement.mutate(req.id, {
                      onSuccess: () => toast.success(`Требование ${index + 1} удалено`),
                      onError: fail,
                    })
                  }
                />
              </li>
            );
          })}
        </ol>
      ) : (
        <p className="mt-4 mb-0 text-muted-foreground">
          Требований пока нет. Попросите ИИ сформировать их по методичке или добавьте вручную.
        </p>
      )}

      <Button type="button" variant="dashed" className="mt-3" onClick={() => setDialog({ mode: "add" })}>
        Добавить требование
      </Button>

      <RequirementDialog
        open={dialog !== null}
        onOpenChange={(open) => !open && setDialog(null)}
        position={dialog?.mode === "edit" ? dialog.position : items.length + 1}
        initial={dialog?.mode === "edit" ? dialog.requirement : undefined}
        onSubmit={(values) =>
          dialog?.mode === "edit"
            ? m.updateRequirement.mutateAsync({ rid: dialog.requirement.id, body: values })
            : m.addRequirement.mutateAsync(values)
        }
      />
    </SectionCard>
  );
}
