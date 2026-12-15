"use client"

import Link from "next/link"
import { useQuery } from "@tanstack/react-query"
import { PencilIcon } from "lucide-react"

import { queryKeys } from "@/shared/api"
import { useTimeZone } from "@/shared/auth"
import { routes } from "@/shared/config"
import { formatDayMonth } from "@/shared/lib/date"
import { channels, useChannel } from "@/shared/ws"
import { BackButton } from "@/shared/ui/back-button"
import { Button } from "@/shared/ui/button"
import { PageContainer, PageHeader } from "@/shared/ui/page"
import { Skeleton } from "@/shared/ui/skeleton"
import { EmptyState, ListSkeleton, QueryState } from "@/shared/ui/states"

import { assignmentDetailQuery, assignmentSubmissionsQuery } from "../api/queries"
import { AssignmentCriteria } from "./assignment-criteria"
import { AssignmentStats } from "./assignment-stats"
import { SavedChecks } from "./saved-checks"
import { SimilarityPanel } from "./similarity-panel"
import { SubmissionsTable } from "./submissions-table"

const FORMAT_LABEL = {
  github: "сдача ссылкой на GitHub",
  archive: "сдача ZIP-архивом проекта",
  file: "сдача файлом",
} as const

function HeaderSkeleton() {
  return (
    <div aria-hidden="true" className="flex flex-col gap-3">
      <Skeleton className="h-5 w-48" />
      <Skeleton className="h-8 w-2/3" />
      <Skeleton className="h-5 w-1/2" />
    </div>
  )
}

/** Экран 6: сводка по работе и таблица студентов группы. */
export function TeacherAssignmentPage({ assignmentId }: { assignmentId: string }) {
  const timeZone = useTimeZone()
  const detail = useQuery(assignmentDetailQuery(assignmentId))
  const submissions = useQuery(assignmentSubmissionsQuery(assignmentId))

  // `submission.updated` — перечитать строку таблицы и счётчики (ключ задания покрывает оба запроса)
  useChannel(channels.assignment(assignmentId), {
    invalidate: [queryKeys.teacher.assignment(assignmentId)],
  })

  const title = detail.data?.title

  return (
    <PageContainer>
      <QueryState query={detail} loading={<HeaderSkeleton />} errorTitle="Не удалось загрузить работу">
        {(assignment) => (
          <>
            <PageHeader
              breadcrumbs={[{ label: "Работы", href: routes.teacher.home() }, { label: assignment.title }]}
              title={assignment.title}
              description={[
                assignment.discipline.name,
                assignment.group.name,
                `дедлайн ${formatDayMonth(assignment.deadline_at, timeZone)}`,
                FORMAT_LABEL[assignment.submission_format],
              ].join(" · ")}
              actions={
                <Button variant="outline" asChild>
                  <Link href={routes.teacher.assignmentEdit(assignment.id)} className="text-foreground no-underline">
                    <PencilIcon data-icon="inline-start" aria-hidden="true" />
                    Редактировать
                  </Link>
                </Button>
              }
            />
            <AssignmentStats counters={assignment.counters} />
          </>
        )}
      </QueryState>

      <QueryState
        query={submissions}
        loading={<ListSkeleton rows={6} />}
        errorTitle="Не удалось загрузить сдачи"
        isEmpty={(data) => data.items.length === 0}
        empty={<EmptyState title="В группе нет студентов" description="Таблица заполнится, когда в группу добавят студентов." />}
      >
        {(data) => (
          <section aria-label={title ? `Сдачи: ${title}` : "Сдачи студентов"}>
            <SubmissionsTable rows={data.items} timeZone={timeZone} />
          </section>
        )}
      </QueryState>

      {detail.data && detail.data.requirements.length > 0 && <AssignmentCriteria requirements={detail.data.requirements} />}
      {detail.data && detail.data.submission_format !== "file" && <SimilarityPanel assignmentId={assignmentId} />}
      <SavedChecks assignmentId={assignmentId} />

      <BackButton href={routes.teacher.home()} />
    </PageContainer>
  )
}
