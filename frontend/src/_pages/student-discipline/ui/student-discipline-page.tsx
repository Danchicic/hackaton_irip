"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { PipelineStatusBadge, WorkStatusBadge } from "@/entities/student-work";
import type { ApiSchema } from "@/shared/api";
import { useTimeZone } from "@/shared/auth";
import { routes } from "@/shared/config";
import { formatDayMonth } from "@/shared/lib/date";
import { BackButton } from "@/shared/ui/back-button";
import { PageContainer, PageHeader } from "@/shared/ui/page";
import { Skeleton } from "@/shared/ui/skeleton";
import { EmptyState, ListSkeleton, QueryState } from "@/shared/ui/states";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";

import { disciplineAssignmentsQuery } from "../api/discipline-assignments";

type Row = ApiSchema<"StudentAssignmentRow">;

function AssignmentsTable({ rows, timeZone }: { rows: Row[]; timeZone: string }) {
  return (
    <Table className="min-w-[760px]">
      <TableHeader>
        <TableRow>
          <TableHead scope="col" className="w-[42%]">Работа</TableHead>
          <TableHead scope="col" className="w-[16%]">Дедлайн</TableHead>
          <TableHead scope="col" className="w-[16%]">Статус</TableHead>
          <TableHead scope="col" className="w-[16%]">Пайплайн</TableHead>
          <TableHead scope="col" className="w-[10%]">Оценка</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.id} className="relative hover:bg-muted/60">
            <TableHead
              scope="row"
              className="h-auto py-[18px] text-sm font-semibold whitespace-normal text-foreground"
            >
              {/* растянутая ссылка: кликабельна вся строка */}
              <Link
                href={routes.student.assignment(row.id)}
                className="text-foreground no-underline after:absolute after:inset-0 after:content-[''] hover:text-primary focus-visible:outline-2 focus-visible:outline-ring"
              >
                {row.title}
              </Link>
            </TableHead>
            <TableCell className="py-[18px] text-muted-foreground">
              {formatDayMonth(row.deadline_at, timeZone)}
            </TableCell>
            <TableCell className="py-[18px]">
              <WorkStatusBadge status={row.status} />
            </TableCell>
            <TableCell className="py-[18px]">
              <PipelineStatusBadge status={row.submission_format === "github" ? row.pipeline_status : null} />
            </TableCell>
            <TableCell className="py-[18px] font-bold">{row.grade ?? "—"}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function HeaderSkeleton() {
  return (
    <div aria-hidden="true" className="flex flex-col gap-3">
      <Skeleton className="h-5 w-48" />
      <Skeleton className="h-8 w-80" />
      <Skeleton className="h-5 w-96 max-w-full" />
    </div>
  );
}

/** Экраны С2, С2а — предмет: список практических работ с дедлайнами, статусами и оценками. */
export function StudentDisciplinePage({ disciplineId }: { disciplineId: string }) {
  const query = useQuery(disciplineAssignmentsQuery(disciplineId));
  const timeZone = useTimeZone();

  return (
    <PageContainer>
      <QueryState
        query={query}
        loading={
          <>
            <HeaderSkeleton />
            <ListSkeleton rows={3} />
          </>
        }
        errorTitle="Не удалось загрузить предмет"
      >
        {(data) => (
          <>
            <PageHeader
              breadcrumbs={[{ label: "Предметы", href: routes.student.home() }, { label: data.discipline.name }]}
              title={data.discipline.name}
              description={`Преподаватель: ${data.teacher.short_name} · группа ${data.group.name}`}
            />
            {data.items.length === 0 ? (
              <EmptyState
                title="Работ пока нет"
                description="Опубликованные преподавателем работы появятся здесь."
              />
            ) : (
              <AssignmentsTable rows={data.items} timeZone={timeZone} />
            )}
          </>
        )}
      </QueryState>
      <BackButton href={routes.student.home()} />
    </PageContainer>
  );
}
