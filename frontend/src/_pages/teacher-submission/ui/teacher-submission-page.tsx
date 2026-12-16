"use client"

import { useQuery } from "@tanstack/react-query"
import { toast } from "sonner"

import { downloadFile, getErrorMessage, queryKeys } from "@/shared/api"
import { useTimeZone } from "@/shared/auth"
import { routes } from "@/shared/config"
import { formatDateTime } from "@/shared/lib/date"
import { channels, useChannel } from "@/shared/ws"
import { BackButton } from "@/shared/ui/back-button"
import { PageContainer, PageHeader } from "@/shared/ui/page"
import { Skeleton } from "@/shared/ui/skeleton"
import { QueryState } from "@/shared/ui/states"

import { submissionQuery } from "../api/queries"
import {
  aiGenerationMetric,
  repoLabel,
  requirementsMetric,
  similarityMetric,
  type TeacherSubmission,
} from "../model/metrics"
import { AiDetectionCard } from "./ai-detection-card"
import { GradeCard } from "./grade-card"
import { MetricCards } from "./metric-cards"
import { QuestionsTabs } from "./questions-tabs"
import { RequirementsCard } from "./requirements-card"
import { SourceViewerProvider } from "./source-viewer"
import { SubmissionChat } from "./submission-chat"

function SubmittedLine({ submission, timeZone }: { submission: TeacherSubmission; timeZone: string }) {
  const { attempt } = submission
  const file = attempt.file
  return (
    <>
      Сдано {formatDateTime(attempt.submitted_at, timeZone)}
      {attempt.number > 1 && ` · попытка ${attempt.number}`} ·{" "}
      {attempt.kind === "github" && attempt.repo_url ? (
        <a href={attempt.repo_url} target="_blank" rel="noreferrer" className="font-medium no-underline">
          {repoLabel(attempt.repo_url)}
        </a>
      ) : file ? (
        <button
          type="button"
          title="Скачать файл"
          className="cursor-pointer border-0 bg-transparent p-0 font-medium text-primary hover:text-primary-hover hover:underline focus-visible:underline"
          onClick={() =>
            void downloadFile(file.id, file.original_name).catch((error: unknown) => toast.error(getErrorMessage(error)))
          }
        >
          {file.original_name}
        </button>
      ) : null}
    </>
  )
}

function PageSkeleton() {
  return (
    <div aria-hidden="true" className="flex flex-col gap-6">
      <div className="flex flex-col gap-3">
        <Skeleton className="h-5 w-72" />
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-5 w-80" />
      </div>
      <div className="flex flex-wrap gap-6">
        <Skeleton className="h-[420px] min-w-0 flex-[999_1_560px] rounded-xl" />
        <Skeleton className="h-[420px] min-w-0 flex-[1_1_360px] rounded-xl" />
      </div>
    </div>
  )
}

/** Экран 7: работа студента — сигналы, требования, вопросы, оценка и чат с агентом. */
export function TeacherSubmissionPage({ submissionId }: { submissionId: string }) {
  const timeZone = useTimeZone()
  const query = useQuery(submissionQuery(submissionId))

  // статусы проверки, оценка, вопросы, замечания, `sandbox.status`, `ai_detection.updated` — перечитываем сдачу
  // и вложенные запросы
  useChannel(channels.submission(submissionId), {
    invalidate: [queryKeys.teacher.submission(submissionId)],
  })

  const assignmentHref = query.data ? routes.teacher.assignment(query.data.assignment.id) : routes.teacher.home()

  return (
    <PageContainer className="max-w-[1200px]">
      <QueryState query={query} loading={<PageSkeleton />} errorTitle="Не удалось загрузить работу студента">
        {(submission) => (
          <SourceViewerProvider submissionId={submission.id}>
            <PageHeader
              breadcrumbs={[
                { label: "Работы", href: routes.teacher.home() },
                { label: submission.assignment.title, href: routes.teacher.assignment(submission.assignment.id) },
                { label: submission.student.full_name },
              ]}
              title={submission.student.full_name}
              description={<SubmittedLine submission={submission} timeZone={timeZone} />}
            />
            <div className="flex flex-wrap items-start gap-6">
              <div className="flex min-w-0 flex-[999_1_560px] flex-col gap-6">
                <MetricCards
                  items={[
                    similarityMetric(submission.metrics),
                    aiGenerationMetric(submission.metrics),
                    requirementsMetric(submission),
                  ]}
                />
                <RequirementsCard submission={submission} />
                <AiDetectionCard submission={submission} />
                <QuestionsTabs submission={submission} />
              </div>
              <div className="flex min-w-0 flex-[1_1_360px] flex-col gap-6">
                <GradeCard key={submission.grade?.graded_at ?? "new"} submission={submission} />
                <SubmissionChat submission={submission} />
              </div>
            </div>
          </SourceViewerProvider>
        )}
      </QueryState>
      <BackButton href={assignmentHref} />
    </PageContainer>
  )
}
