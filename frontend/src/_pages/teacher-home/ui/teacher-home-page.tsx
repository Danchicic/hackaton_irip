"use client";

import { useState } from "react";
import Link from "next/link";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { PlusIcon, SearchIcon } from "lucide-react";
import { toast } from "sonner";

import { getErrorMessage, queryKeys } from "@/shared/api";
import { routes } from "@/shared/config";
import { formatCount, WORDS } from "@/shared/lib/plural";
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
import { Input } from "@/shared/ui/input";
import { PageContainer, PageHeader } from "@/shared/ui/page";
import { Spinner } from "@/shared/ui/spinner";
import { EmptyState, ErrorState, ListSkeleton } from "@/shared/ui/states";

import { assignmentListQuery, deleteAssignment, type AssignmentRow } from "../api/assignments";
import {
  countFilters,
  EMPTY_FILTERS,
  nextSort,
  PAGE_SIZE,
  toListParams,
  type Filters,
  type SortState,
} from "../model/list-state";
import { useDebouncedValue } from "../model/use-debounced-value";
import { AssignmentsTable } from "./assignments-table";
import { FiltersSheet } from "./filters-sheet";

/** Экраны 1 и 1а: список работ преподавателя с поиском, сортировкой и фильтрами. */
export function TeacherHomePage() {
  const [q, setQ] = useState("");
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [sort, setSort] = useState<SortState>(null);
  const [toDelete, setToDelete] = useState<AssignmentRow | null>(null);
  const search = useDebouncedValue(q);

  const list = useQuery({
    ...assignmentListQuery({ ...toListParams(search, filters, sort), limit: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  // «Осенний семестр · 4 работы» — все работы семестра, без поиска и фильтров
  const summary = useQuery(assignmentListQuery({ limit: 0 }));
  const semester = summary.data?.semester ?? list.data?.semester;

  const narrowed = Boolean(search.trim()) || countFilters(filters) > 0;
  const description = summary.data
    ? [semester?.name, formatCount(summary.data.total, WORDS.work)].filter(Boolean).join(" · ")
    : " ";

  return (
    <PageContainer width="wide">
      <PageHeader title="Работы" description={description} />

      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
        <Button asChild>
          <Link href={routes.teacher.newAssignment()} className="text-primary-foreground no-underline">
            <PlusIcon data-icon="inline-start" aria-hidden="true" />
            Загрузить работу
          </Link>
        </Button>
        <div className="flex max-w-[480px] min-w-0 flex-[1_1_340px] items-center gap-2.5">
          <div className="relative min-w-0 flex-1">
            <label htmlFor="search" className="sr-only">
              Поиск по работам
            </label>
            <SearchIcon
              aria-hidden="true"
              className="pointer-events-none absolute top-[13px] left-3.5 size-[18px] text-muted-foreground"
            />
            <Input
              id="search"
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Поиск по названию, группе или дисциплине"
              className="pl-[42px]"
              maxLength={200}
            />
          </div>
          <FiltersSheet q={search} applied={filters} onApply={setFilters} />
        </div>
      </div>

      {list.isPending ? (
        <ListSkeleton rows={4} />
      ) : list.isError ? (
        <ErrorState error={list.error} title="Не удалось загрузить работы" onRetry={() => void list.refetch()} />
      ) : list.data.items.length === 0 ? (
        narrowed ? (
          <EmptyState title="Ничего не найдено" description="Попробуйте другое название, группу или дисциплину." />
        ) : (
          <EmptyState
            title="Работ пока нет"
            description="Создайте первую практическую работу кнопкой «Загрузить работу»."
          />
        )
      ) : (
        <div aria-busy={list.isFetching} className="flex flex-col gap-3">
          <AssignmentsTable
            rows={list.data.items}
            sort={sort}
            onSort={(key) => setSort((s) => nextSort(s, key))}
            onDelete={setToDelete}
          />
          {list.data.total > list.data.items.length && (
            <p className="text-[13px] text-muted-foreground">
              Показаны первые {list.data.items.length} из {list.data.total}. Уточните поиск или фильтры.
            </p>
          )}
        </div>
      )}

      <DeleteAssignmentDialog row={toDelete} onClose={() => setToDelete(null)} />
    </PageContainer>
  );
}

function DeleteAssignmentDialog({ row, onClose }: { row: AssignmentRow | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: deleteAssignment,
    onSuccess: () => {
      toast.success("Работа удалена");
      onClose();
    },
    onError: (error) => toast.error(getErrorMessage(error)),
    onSettled: () => queryClient.invalidateQueries({ queryKey: queryKeys.teacher.assignments() }),
  });

  return (
    <Dialog open={row !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent showCloseButton={false}>
        <DialogHeader className="gap-1">
          <DialogTitle>Удалить работу?</DialogTitle>
          <DialogDescription>
            {row ? `«${row.title}» пропадёт из списка, студенты перестанут её видеть.` : null}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="outline">Отмена</Button>
          </DialogClose>
          <Button
            variant="destructive"
            className="border-danger/30"
            disabled={remove.isPending}
            onClick={() => row && remove.mutate(row.id)}
          >
            {remove.isPending && <Spinner data-icon="inline-start" aria-hidden="true" />}
            Удалить
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
