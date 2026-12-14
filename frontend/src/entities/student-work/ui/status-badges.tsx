import { Badge } from "@/shared/ui/badge";

import { PIPELINE_STATUS, WORK_STATUS, type PipelineRunStatus, type StudentWorkStatus } from "../model/status";

/** Бейдж статуса работы студента: «Не сдано», «На проверке», «Проверено»… */
export function WorkStatusBadge({ status, className }: { status: StudentWorkStatus; className?: string }) {
  const look = WORK_STATUS[status];
  return (
    <Badge variant={look.tone} className={className}>
      {look.label}
    </Badge>
  );
}

/** Бейдж запуска пайплайна (С2): «Успешно», «Ошибка»; без запуска — серое «—». */
export function PipelineStatusBadge({ status }: { status: PipelineRunStatus | null }) {
  if (!status) {
    return (
      <span className="text-muted-foreground" aria-label="Нет данных">
        —
      </span>
    );
  }
  const look = PIPELINE_STATUS[status];
  return <Badge variant={look.tone}>{look.label}</Badge>;
}
