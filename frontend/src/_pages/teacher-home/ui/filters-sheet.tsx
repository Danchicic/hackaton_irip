"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { SlidersHorizontalIcon, XIcon } from "lucide-react";

import { formatCount, WORDS } from "@/shared/lib/plural";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { Sheet, SheetClose, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/shared/ui/sheet";
import { ErrorState, LoadingState } from "@/shared/ui/states";

import { assignmentListQuery, teacherFiltersQuery } from "../api/assignments";
import { countFilters, EMPTY_FILTERS, toListParams, type Filters } from "../model/list-state";
import { GroupTree } from "./group-tree";
import { STATUS_VIEW } from "./status-badge";

const EYEBROW = "text-xs font-semibold tracking-[0.04em] text-muted-foreground uppercase";

type FiltersSheetProps = {
  q: string;
  applied: Filters;
  onApply: (filters: Filters) => void;
};

/**
 * Кнопка фильтров и панель справа (экран 1а). Выбор в панели — черновик:
 * таблица меняется по «Показать: N работ». N — тот же запрос списка с `limit=0`.
 */
export function FiltersSheet({ q, applied, onApply }: FiltersSheetProps) {
  const [open, setOpen] = useState(false);
  const count = countFilters(applied);

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button
          variant="outline"
          size="icon"
          className="relative flex-none px-0"
          aria-label={count ? `Фильтры, выбрано: ${count}` : "Фильтры"}
        >
          <SlidersHorizontalIcon aria-hidden="true" className="size-5" />
          {count > 0 && (
            <Badge variant="count" className="absolute -top-1.5 -right-1.5 h-[18px]" aria-hidden="true">
              {count}
            </Badge>
          )}
        </Button>
      </SheetTrigger>
      <SheetContent
        side="right"
        showCloseButton={false}
        className="gap-0 border-border bg-card shadow-[-12px_0_32px_rgba(20,23,31,0.08)] data-[side=right]:sm:max-w-[360px]"
        overlayClassName="bg-[rgba(20,23,31,0.32)] supports-backdrop-filter:backdrop-blur-none"
      >
        {open && <FiltersPanel q={q} initial={applied} onApply={(f) => {
              onApply(f);
              setOpen(false);
            }} />}
      </SheetContent>
    </Sheet>
  );
}

function FiltersPanel({ q, initial, onApply }: { q: string; initial: Filters; onApply: (f: Filters) => void }) {
  const [draft, setDraft] = useState<Filters>(initial);
  const filters = useQuery(teacherFiltersQuery());
  const total = useQuery({
    ...assignmentListQuery({ ...toListParams(q, draft, null), limit: 0 }),
    placeholderData: (prev) => prev,
  });

  const set = <K extends keyof Filters>(key: K, value: Filters[K]) => setDraft((d) => ({ ...d, [key]: value }));
  const applyLabel = total.data ? `Показать: ${formatCount(total.data.total, WORDS.work)}` : "Показать";

  return (
    <>
      <div className="flex items-center justify-between border-b border-border-subtle py-3 pr-3 pl-6">
        <SheetTitle className="text-lg">Фильтры</SheetTitle>
        <SheetDescription className="sr-only">Статус, учебная группа и дисциплина</SheetDescription>
        <SheetClose asChild>
          <Button variant="ghost" size="icon" aria-label="Закрыть" className="text-muted-foreground hover:text-foreground">
            <XIcon aria-hidden="true" className="size-5" />
          </Button>
        </SheetClose>
      </div>

      <div className="flex flex-1 flex-col gap-5 overflow-y-auto px-6 py-5">
        {filters.isPending ? (
          <LoadingState />
        ) : filters.isError ? (
          <ErrorState error={filters.error} onRetry={() => void filters.refetch()} />
        ) : (
          <>
            <div className="flex flex-col gap-2">
              <label htmlFor="f-status" className={EYEBROW}>
                Статус
              </label>
              <NativeSelect
                id="f-status"
                value={draft.status}
                onChange={(e) =>
                  set("status", filters.data.statuses.find((s) => s.value === e.target.value)?.value ?? "")
                }
              >
                <NativeSelectOption value="">Все</NativeSelectOption>
                {filters.data.statuses.map((s) => (
                  <NativeSelectOption key={s.value} value={s.value}>
                    {s.label || STATUS_VIEW[s.value].label}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>

            <fieldset className="m-0 border-0 p-0">
              <legend className={`p-0 ${EYEBROW}`}>Учебная группа</legend>
              <GroupTree
                institutes={filters.data.institutes}
                selected={draft.group_ids}
                onChange={(ids) => set("group_ids", ids)}
              />
            </fieldset>

            <div className="flex flex-col gap-2">
              <label htmlFor="f-course" className={EYEBROW}>
                Дисциплина
              </label>
              <NativeSelect
                id="f-course"
                value={draft.discipline_id}
                onChange={(e) => set("discipline_id", e.target.value)}
              >
                <NativeSelectOption value="">Все</NativeSelectOption>
                {filters.data.disciplines.map((d) => (
                  <NativeSelectOption key={d.id} value={d.id}>
                    {d.name}
                  </NativeSelectOption>
                ))}
              </NativeSelect>
            </div>
          </>
        )}
      </div>

      <div className="flex gap-3 border-t border-border-subtle px-6 py-4">
        <Button variant="outline" className="h-auto min-h-11 flex-1 px-4" onClick={() => setDraft(EMPTY_FILTERS)}>
          Сбросить
        </Button>
        <Button className="h-auto min-h-11 flex-1 px-4 whitespace-normal" onClick={() => onApply(draft)}>
          {applyLabel}
        </Button>
      </div>
    </>
  );
}
