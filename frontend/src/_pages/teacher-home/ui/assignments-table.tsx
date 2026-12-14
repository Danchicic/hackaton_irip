"use client";

import Link from "next/link";
import { ArrowDownIcon, ArrowUpIcon, ChevronsUpDownIcon, EllipsisIcon, PencilIcon, Trash2Icon } from "lucide-react";
import { cn } from "cn";

import { useTimeZone } from "@/shared/auth";
import { routes } from "@/shared/config";
import { formatDayMonth } from "@/shared/lib/date";
import { Button } from "@/shared/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/shared/ui/dropdown-menu";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

import type { AssignmentRow } from "../api/assignments";
import type { SortKey, SortState } from "../model/list-state";
import { AssignmentStatusBadge } from "./status-badge";

const COLUMNS: { key: SortKey; label: string; width: string }[] = [
  { key: "title", label: "Работа", width: "w-[26%]" },
  { key: "group", label: "Группа", width: "w-[12%]" },
  { key: "discipline", label: "Дисциплина", width: "w-[14%]" },
  { key: "created_at", label: "Дата создания", width: "w-[12%]" },
  { key: "deadline", label: "Дедлайн", width: "w-[11%]" },
  { key: "submitted", label: "Сдано", width: "w-[8%]" },
  { key: "status", label: "Статус", width: "w-[12%]" },
];

type AssignmentsTableProps = {
  rows: AssignmentRow[];
  sort: SortState;
  onSort: (key: SortKey) => void;
  onDelete: (row: AssignmentRow) => void;
};

/** Таблица работ экрана 1: сортировка по столбцам (на сервере), меню «Действия». */
export function AssignmentsTable({ rows, sort, onSort, onDelete }: AssignmentsTableProps) {
  const timeZone = useTimeZone();

  return (
    <Table className="min-w-[1000px] text-sm">
      <TableHeader>
        <TableRow className="[&>*]:border-border">
          {COLUMNS.map((col) => {
            const active = sort?.key === col.key;
            const Icon = !active ? ChevronsUpDownIcon : sort.order === "asc" ? ArrowUpIcon : ArrowDownIcon;
            return (
              <TableHead
                key={col.key}
                scope="col"
                aria-sort={active ? (sort.order === "asc" ? "ascending" : "descending") : "none"}
                className={cn(col.width, col.key === "title" && "pl-6")}
              >
                <button
                  type="button"
                  onClick={() => onSort(col.key)}
                  className={cn(
                    "inline-flex h-11 cursor-pointer items-center gap-1.5 rounded-sm text-xs font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/40",
                    active ? "text-foreground" : "text-muted-foreground hover:text-foreground",
                  )}
                >
                  {col.label}
                  <Icon aria-hidden="true" className="size-3.5" strokeWidth={2.2} />
                </button>
              </TableHead>
            );
          })}
          <TableHead scope="col" className="w-[5%] pr-4">
            <span className="sr-only">Действия</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.id}>
            <th scope="row" className="py-[18px] pr-4 pl-6 text-left align-middle font-semibold">
              <Link
                href={routes.teacher.assignment(row.id)}
                className="text-foreground no-underline hover:text-primary hover:underline"
              >
                {row.title}
              </Link>
            </th>
            <TableCell className="py-[18px] text-muted-foreground">{row.group.name}</TableCell>
            <TableCell className="py-[18px] text-muted-foreground">{row.discipline.name}</TableCell>
            <TableCell className="py-[18px] text-muted-foreground">{formatDayMonth(row.created_at, timeZone)}</TableCell>
            <TableCell className="py-[18px] text-muted-foreground">{formatDayMonth(row.deadline_at, timeZone)}</TableCell>
            <TableCell className="py-[18px] whitespace-nowrap">
              {row.submitted_count} из {row.total_students}
            </TableCell>
            <TableCell className="py-[18px]">
              <AssignmentStatusBadge status={row.status} />
            </TableCell>
            <TableCell className="py-0 pr-4 pl-0 text-right">
              <RowMenu row={row} onDelete={onDelete} />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function RowMenu({ row, onDelete }: { row: AssignmentRow; onDelete: (row: AssignmentRow) => void }) {
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          aria-label={`Действия: ${row.title}`}
          className="text-foreground hover:bg-muted hover:text-foreground"
        >
          <EllipsisIcon aria-hidden="true" className="size-5" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-[180px]">
        <DropdownMenuItem asChild>
          <Link href={routes.teacher.assignmentEdit(row.id)} className="text-foreground no-underline">
            <PencilIcon aria-hidden="true" />
            Изменить
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem variant="destructive" onSelect={() => onDelete(row)}>
          <Trash2Icon aria-hidden="true" />
          Удалить
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
