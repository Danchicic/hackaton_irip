"use client";

import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { studentAssignmentQuery } from "@/entities/student-work";
import { PageContainer } from "@/shared/ui/page";
import { QueryState } from "@/shared/ui/states";

import { SubmittedView } from "./submitted-view";
import { TaskView } from "./task-view";

/**
 * `/student/assignments/[id]`: до сдачи — задание (С3, С3а), после — состояние сдачи (С5, С5а).
 * `?view=task` открывает задание и для сданной работы («Открыть задание и требования»).
 */
export function StudentAssignmentPage({ assignmentId }: { assignmentId: string }) {
  const query = useQuery(studentAssignmentQuery(assignmentId));
  const showTask = useSearchParams().get("view") === "task";

  return (
    <PageContainer className="max-w-[1200px]">
      <QueryState query={query} errorTitle="Не удалось загрузить работу">
        {(assignment) =>
          assignment.submission === null || showTask ? (
            <TaskView assignment={assignment} />
          ) : (
            <SubmittedView assignment={assignment} />
          )
        }
      </QueryState>
    </PageContainer>
  );
}
