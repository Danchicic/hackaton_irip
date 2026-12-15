"use client";

import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { CheckIcon, ChevronDownIcon } from "lucide-react";

import { AgentChat, assignmentDraftChatAdapter, type AssignmentChatContext } from "@/features/agent-chat";
import type { AssignmentDraft } from "@/features/assignment-draft";
import { queryKeys } from "@/shared/api";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from "@/shared/ui/dropdown-menu";

import { RequirementsEditor } from "./requirements-editor";

function contextLabel({ useMethodology, useMemory }: AssignmentChatContext) {
  if (useMethodology && useMemory) return "Методичка + память";
  if (useMethodology) return "Методичка";
  if (useMemory) return "Память";
  return "Без контекста";
}

/** «Контекст · Методичка + память ▾» под полем чата (экран 3): что агент учитывает в ответе. */
function ContextMenu({
  value,
  onChange,
  methodologyName,
}: {
  value: AssignmentChatContext;
  onChange: (value: AssignmentChatContext) => void;
  methodologyName: string | null;
}) {
  const items = [
    {
      key: "useMethodology" as const,
      title: "Методичка",
      hint: methodologyName ?? "Методичка не загружена",
      disabled: !methodologyName,
    },
    {
      key: "useMemory" as const,
      title: "Личностный профиль",
      hint: "Правила дисциплин и ваши повторяющиеся уточнения из прошлых заданий",
      disabled: false,
    },
  ];
  return (
    <div className="mt-1 flex max-w-[362px] items-center">
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger asChild>
          <button
            type="button"
            className="flex h-11 cursor-pointer items-center gap-1.5 rounded-lg px-2 text-sm text-foreground outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/40"
          >
            <span className="text-muted-foreground">Контекст</span>
            <span className="font-medium">{contextLabel(value)}</span>
            <ChevronDownIcon aria-hidden="true" className="size-4 text-muted-foreground" />
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent side="top" align="start" aria-label="Контекст для ИИ" className="w-[300px] rounded-[14px]">
          {items.map((item) => (
            <DropdownMenuCheckboxItem
              key={item.key}
              checked={value[item.key] && !item.disabled}
              disabled={item.disabled}
              onCheckedChange={(checked) => onChange({ ...value, [item.key]: checked })}
              onSelect={(event) => event.preventDefault()}
              className="min-h-14 cursor-pointer gap-3 rounded-[10px] px-3 py-2 [&>[data-slot=dropdown-menu-checkbox-item-indicator]]:hidden"
            >
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{item.title}</span>
                <span className="block truncate text-xs text-muted-foreground">{item.hint}</span>
              </span>
              <CheckIcon
                aria-hidden="true"
                strokeWidth={2.4}
                className={value[item.key] && !item.disabled ? "size-[18px] text-primary" : "size-[18px] opacity-0"}
              />
            </DropdownMenuCheckboxItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

/**
 * Шаг 2 «Требования» (экраны 3, 3а): чат с AssignmentAgent слева (общий виджет `AgentChat`),
 * редактируемый список требований справа. Изменения от агента приходят `draft.updated`.
 */
export function RequirementsStep({ draft }: { draft: AssignmentDraft }) {
  const queryClient = useQueryClient();
  const id = draft.assignment_id;
  const methodologyName = draft.methodology?.original_name ?? null;
  const [context, setContext] = useState<AssignmentChatContext>({ useMethodology: true, useMemory: true });
  const effective = { ...context, useMethodology: context.useMethodology && Boolean(methodologyName) };
  const refreshDraft = () =>
    void queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignmentDraft(id), exact: true });

  return (
    <div className="flex flex-wrap items-start gap-6">
      <AgentChat
        adapter={assignmentDraftChatAdapter(id, effective)}
        title="Чат с ИИ"
        variant="comfortable"
        placeholder="Уточните или добавьте требование…"
        emptyState={
          methodologyName
            ? "Попросите ИИ сформировать требования по методичке и уточните их — список справа обновится."
            : "Опишите, что должно быть в работе, — ИИ предложит требования. Список справа можно править вручную."
        }
        suggestions={methodologyName ? ["Сформируй требования по методичке"] : undefined}
        composerFooter={<ContextMenu value={effective} onChange={setContext} methodologyName={methodologyName} />}
        onDraftUpdated={refreshDraft}
        onRunFinished={refreshDraft}
        className="flex-[999_1_480px]"
      />
      <RequirementsEditor draft={draft} />
    </div>
  );
}
