"use client";

import { useQuery } from "@tanstack/react-query";

import { FORMAT_PHRASE, shortAssignmentTitle, studentAssignmentQuery, studentSubmissionQuery } from "@/entities/student-work";
import { useTimeZone } from "@/shared/auth";
import { routes } from "@/shared/config";
import { formatDayMonth } from "@/shared/lib/date";
import { PageContainer, PageHeader } from "@/shared/ui/page";
import { LoadingState, QueryState } from "@/shared/ui/states";

import { SubmitForm } from "./submit-form";

/** Экраны С4, С4а — сдача работы ссылкой на GitHub или файлом. */
export function StudentSubmitPage({ assignmentId }: { assignmentId: string }) {
  const query = useQuery(studentAssignmentQuery(assignmentId));
  const timeZone = useTimeZone();
  const hasSubmission = Boolean(query.data?.submission);
  // при пересдаче GitHub подставляем прежнюю ссылку
  const previous = useQuery({ ...studentSubmissionQuery(assignmentId), enabled: hasSubmission });

  return (
    <PageContainer width="narrow" className="gap-6">
      <QueryState query={query} errorTitle="Не удалось загрузить работу">
        {(assignment) => (
          <>
            <PageHeader
              breadcrumbs={[
                { label: "Предметы", href: routes.student.home() },
                { label: assignment.discipline.name, href: routes.student.discipline(assignment.discipline.id) },
                { label: shortAssignmentTitle(assignment.title), href: routes.student.assignmentTask(assignment.id) },
                { label: "Сдача" },
              ]}
              title="Сдача работы"
              description={[
                assignment.title,
                `дедлайн ${formatDayMonth(assignment.deadline_at, timeZone)}`,
                assignment.submission_format === "file" ? FORMAT_PHRASE.file : null,
              ]
                .filter(Boolean)
                .join(" · ")}
            />
            {hasSubmission && previous.isPending ? (
              <LoadingState />
            ) : (
              <SubmitForm assignment={assignment} previousRepoUrl={previous.data?.attempt.repo_url} />
            )}
          </>
        )}
      </QueryState>
    </PageContainer>
  );
}
