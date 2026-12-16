"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { shortAssignmentTitle, studentSubmissionQuery, WorkStatusBadge } from "@/entities/student-work";
import { queryKeys, type ApiSchema } from "@/shared/api";
import { useTimeZone } from "@/shared/auth";
import { routes } from "@/shared/config";
import { formatDateTime, formatDayMonth } from "@/shared/lib/date";
import { channels, useChannel } from "@/shared/ws";
import { Alert, AlertDescription, AlertTitle } from "@/shared/ui/alert";
import { BackButton } from "@/shared/ui/back-button";
import { PageHeader } from "@/shared/ui/page";
import { QueryState } from "@/shared/ui/states";

import { applyLiveLogEvent, type LiveLog } from "../model/pipeline";
import { PipelineCard } from "./pipeline-card";
import { AssignmentAsideCard, FeedbackCard, GradeCard, MyWorkCard, QuestionsCard } from "./submitted-parts";

type Assignment = ApiSchema<"StudentAssignment">;
type Submission = ApiSchema<"StudentSubmission">;

/**
 * Подписка на `submission:{id}`: события перечитывают сдачу и работу (статус, этапы, оценка),
 * `pipeline.log` — живой вывод этапа.
 */
function useSubmissionEvents(assignmentId: string, submissionId: string) {
  const [liveLog, setLiveLog] = useState<LiveLog>({});
  useChannel(channels.submission(submissionId), {
    invalidate: [queryKeys.student.assignment(assignmentId), queryKeys.student.disciplines()],
    onEvent: (event) => {
      if (event.event === "pipeline.log" || event.event === "pipeline.stage_started") {
        setLiveLog((log) => applyLiveLogEvent(log, event.event, event.data));
      }
    },
  });
  return liveLog;
}

function SubmittedContent({ assignment, submission }: { assignment: Assignment; submission: Submission }) {
  const timeZone = useTimeZone();
  const liveLog = useSubmissionEvents(assignment.id, submission.id);

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: "Предметы", href: routes.student.home() },
          { label: assignment.discipline.name, href: routes.student.discipline(assignment.discipline.id) },
          { label: shortAssignmentTitle(assignment.title) },
        ]}
        title={assignment.title}
        badge={<WorkStatusBadge status={submission.status} />}
        description={`Сдано ${formatDateTime(submission.attempt.submitted_at, timeZone)} · дедлайн ${formatDayMonth(assignment.deadline_at, timeZone)}`}
      />
      <div className="flex flex-wrap items-start gap-6">
        <div className="flex min-w-0 flex-[999_1_560px] flex-col gap-6">
          {submission.autocheck_notice && (
            <Alert>
              <AlertTitle>Автопроверка: технический сбой</AlertTitle>
              <AlertDescription>{submission.autocheck_notice}</AlertDescription>
            </Alert>
          )}
          {submission.pipeline && (
            <PipelineCard assignmentId={assignment.id} pipeline={submission.pipeline} liveLog={liveLog} />
          )}
          <MyWorkCard assignmentId={assignment.id} submission={submission} timeZone={timeZone} />
          <QuestionsCard submission={submission} />
          {submission.feedback.length > 0 && <FeedbackCard feedback={submission.feedback} />}
        </div>
        <div className="flex min-w-0 flex-[1_1_320px] flex-col gap-6">
          <GradeCard grade={submission.grade} timeZone={timeZone} />
          <AssignmentAsideCard assignment={assignment} />
        </div>
      </div>
      <BackButton href={routes.student.discipline(assignment.discipline.id)} />
    </>
  );
}

/** Экраны С5, С5а — работа после сдачи: пайплайн (GitHub), моя работа, вопросы, замечания, оценка. */
export function SubmittedView({ assignment }: { assignment: Assignment }) {
  const query = useQuery(studentSubmissionQuery(assignment.id));
  return (
    <QueryState query={query} errorTitle="Не удалось загрузить сдачу">
      {(submission) => <SubmittedContent assignment={assignment} submission={submission} />}
    </QueryState>
  );
}
