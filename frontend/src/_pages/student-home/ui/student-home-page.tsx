"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import type { ApiSchema } from "@/shared/api";
import { useTimeZone } from "@/shared/auth";
import { routes } from "@/shared/config";
import { formatDayMonth } from "@/shared/lib/date";
import { formatCount, pluralize, WORDS } from "@/shared/lib/plural";
import { Badge } from "@/shared/ui/badge";
import { PageContainer, PageHeader, SectionTitle } from "@/shared/ui/page";
import { Skeleton } from "@/shared/ui/skeleton";
import { EmptyState, QueryState } from "@/shared/ui/states";

import { studentDisciplinesQuery } from "../api/disciplines";

type Discipline = ApiSchema<"StudentDiscipline">;

/** «1 работа ждёт сдачи», «2 работы ждут сдачи». */
function pendingLabel(count: number): string {
  return `${formatCount(count, WORDS.work)} ${pluralize(count, ["ждёт", "ждут", "ждут"])} сдачи`;
}

function DisciplineCard({ discipline, timeZone }: { discipline: Discipline; timeZone: string }) {
  const meta = [
    formatCount(discipline.total_count, WORDS.work),
    discipline.nearest_deadline_at && `дедлайн ${formatDayMonth(discipline.nearest_deadline_at, timeZone)}`,
  ]
    .filter(Boolean)
    .join(" · ");

  return (
    <Link
      href={routes.student.discipline(discipline.id)}
      className="flex flex-col gap-4 rounded-xl border border-border bg-card px-6 pt-5 pb-6 text-foreground no-underline transition-colors hover:border-primary hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/40 focus-visible:outline-none"
    >
      <div>
        <SectionTitle size="lg">{discipline.name}</SectionTitle>
        <p className="mt-1 mb-0 text-muted-foreground">Преподаватель: {discipline.teacher.short_name}</p>
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        {discipline.pending_count > 0 ? (
          <Badge variant="warning">{pendingLabel(discipline.pending_count)}</Badge>
        ) : discipline.all_submitted && discipline.total_count > 0 ? (
          <Badge variant="success">Всё сдано</Badge>
        ) : null}
        <span className="text-[13px] text-muted-foreground">
          {discipline.total_count > 0 ? meta : "Работ пока нет"}
        </span>
      </div>
    </Link>
  );
}

const GRID = "grid grid-cols-[repeat(auto-fill,minmax(min(300px,100%),1fr))] gap-6";

function CardsSkeleton() {
  return (
    <div className={GRID} aria-hidden="true">
      {Array.from({ length: 3 }, (_, i) => (
        <div key={i} className="flex flex-col gap-4 rounded-xl border border-border bg-card px-6 pt-5 pb-6">
          <Skeleton className="h-6 w-2/3" />
          <Skeleton className="h-4 w-1/2" />
          <Skeleton className="h-5 w-3/4" />
        </div>
      ))}
    </div>
  );
}

/** Экран С1 — «Мои предметы»: карточки дисциплин группы студента. */
export function StudentHomePage() {
  const query = useQuery(studentDisciplinesQuery());
  const timeZone = useTimeZone();

  return (
    <PageContainer>
      <PageHeader title="Мои предметы" />
      <QueryState
        query={query}
        loading={<CardsSkeleton />}
        isEmpty={(data) => data.items.length === 0}
        empty={
          <EmptyState
            title="Предметов пока нет"
            description="Когда преподаватель опубликует работу для вашей группы, предмет появится здесь."
          />
        }
      >
        {(data) => (
          <div className={GRID}>
            {data.items.map((discipline) => (
              <DisciplineCard key={discipline.id} discipline={discipline} timeZone={timeZone} />
            ))}
          </div>
        )}
      </QueryState>
    </PageContainer>
  );
}
