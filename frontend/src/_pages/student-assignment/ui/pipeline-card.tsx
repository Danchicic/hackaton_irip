"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronDownIcon, ChevronRightIcon, RotateCwIcon } from "lucide-react";
import { cn } from "@/shared/lib/cn";

import { Alert } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { SectionTitle } from "@/shared/ui/page";
import { Spinner } from "@/shared/ui/spinner";

import { stageLogQuery, useRerunPipeline } from "../api/pipeline";
import {
  defaultOpenStage,
  pipelineSummary,
  STAGE_HAS_LOG,
  STAGE_NAME,
  stageMeta,
  type LiveLog,
  type Pipeline,
  type PipelineStage,
  type StageCode,
  type StageStatus,
} from "../model/pipeline";

/** Пиктограммы и цвета строк этапов — из логики экрана С5 (`docs/design/screens/s5-student-submitted.html`). */
const STAGE_LOOK: Record<StageStatus, { icon: string; iconClass: string; row: string }> = {
  ok: { icon: "M5 12.5l4.5 4.5L19 7.5", iconClass: "text-success", row: "border-border bg-card text-foreground" },
  failed: { icon: "M6 6l12 12M18 6L6 18", iconClass: "text-danger", row: "border-danger-border bg-danger-soft text-foreground" },
  skipped: { icon: "M6 12h12", iconClass: "text-muted-foreground", row: "border-border bg-muted text-muted-foreground" },
  running: {
    icon: "M12 4a8 8 0 1 0 8 8",
    iconClass: "text-primary animate-spin",
    row: "border-info-border bg-primary-soft text-foreground",
  },
  waiting: { icon: "M12 7v5l3 2", iconClass: "text-muted-foreground", row: "border-border bg-muted text-muted-foreground" },
};

const STATUS_TEXT: Record<StageStatus, string> = {
  ok: "успешно",
  failed: "упал",
  skipped: "пропущен",
  running: "выполняется",
  waiting: "ожидает",
};

const SUMMARY_TONE = { danger: "text-danger", success: "text-success", info: "text-primary" } as const;

function StageIcon({ status }: { status: StageStatus }) {
  const look = STAGE_LOOK[status];
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      className={cn("size-4 flex-none", look.iconClass)}
      fill="none"
      stroke="currentColor"
      strokeWidth={2.6}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={look.icon} />
    </svg>
  );
}

/** Тёмный блок лога: вывод этапа и, для упавшего, выдержка ошибки красным. */
function LogBlock({
  id,
  text,
  error,
  loading,
  follow,
}: {
  id: string;
  text: string;
  error?: string | null;
  loading?: boolean;
  /** Прокручивать к последней строке (живой вывод). */
  follow?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (follow && ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [follow, text]);

  return (
    <div
      id={id}
      ref={ref}
      className="mt-1.5 max-h-[420px] overflow-auto rounded-lg bg-code px-3.5 py-3"
      aria-live={follow ? "polite" : undefined}
    >
      {loading && !text ? (
        <div className="flex items-center gap-2 font-mono text-xs text-code-foreground">
          <Spinner aria-hidden="true" className="size-3.5" /> Загрузка лога…
        </div>
      ) : (
        <pre className="m-0 font-mono text-xs leading-[1.6] whitespace-pre-wrap text-code-foreground">
          {text || "Вывода пока нет"}
        </pre>
      )}
      {error && (
        <pre className="m-0 mt-1.5 font-mono text-xs leading-[1.6] font-semibold whitespace-pre-wrap text-code-error">
          {error}
        </pre>
      )}
    </div>
  );
}

/** Лог раскрытого этапа: живой вывод для выполняющегося, полный лог по REST для завершённого. */
function StageLog({
  assignmentId,
  stage,
  liveLines,
  id,
}: {
  assignmentId: string;
  stage: PipelineStage;
  liveLines: string[] | undefined;
  id: string;
}) {
  const running = stage.status === "running";
  const log = useQuery({ ...stageLogQuery(assignmentId, stage.code), enabled: !running });

  if (running) {
    const text = liveLines && liveLines.length > 0 ? liveLines.join("\n") : (stage.log_tail ?? "");
    return <LogBlock id={id} text={text} follow />;
  }
  const text = log.data ?? stage.log_tail ?? "";
  return (
    <>
      <LogBlock id={id} text={text} loading={log.isPending} error={stage.error_excerpt} />
      {log.isError && !text && (
        <p className="m-0 mt-1 text-[13px] text-muted-foreground">Полный лог недоступен.</p>
      )}
    </>
  );
}

function StageRow({
  assignmentId,
  stage,
  open,
  onToggle,
  liveLines,
}: {
  assignmentId: string;
  stage: PipelineStage;
  open: boolean;
  onToggle: () => void;
  liveLines: string[] | undefined;
}) {
  const logId = useId();
  const look = STAGE_LOOK[stage.status];
  const expandable = STAGE_HAS_LOG[stage.status];
  const content = (
    <>
      <StageIcon status={stage.status} />
      <span className="min-w-0 flex-1 font-medium">
        {STAGE_NAME[stage.code]}
        <span className="sr-only"> — {STATUS_TEXT[stage.status]}</span>
      </span>
      <span className="flex-none text-[13px] text-muted-foreground">{stageMeta(stage)}</span>
    </>
  );
  const rowClass = cn(
    "flex min-h-11 w-full items-center gap-2.5 rounded-lg border px-3 text-left text-sm",
    look.row,
  );

  return (
    <li>
      {expandable ? (
        <button
          type="button"
          aria-expanded={open}
          aria-controls={open ? logId : undefined}
          onClick={onToggle}
          className={cn(rowClass, "cursor-pointer focus-visible:ring-3 focus-visible:ring-ring/40 focus-visible:outline-none")}
        >
          {content}
          {open ? (
            <ChevronDownIcon aria-hidden="true" className="size-[18px] flex-none text-muted-foreground" strokeWidth={2.2} />
          ) : (
            <ChevronRightIcon aria-hidden="true" className="size-[18px] flex-none text-muted-foreground" strokeWidth={2.2} />
          )}
        </button>
      ) : (
        <div className={rowClass}>{content}</div>
      )}
      {open && expandable && <StageLog assignmentId={assignmentId} stage={stage} liveLines={liveLines} id={logId} />}
    </li>
  );
}

/** Карточка «Сборка и развёртывание на ВМ» (С5): сводка, этапы с логами, «Запустить заново». */
export function PipelineCard({
  assignmentId,
  pipeline,
  liveLog,
}: {
  assignmentId: string;
  pipeline: Pipeline;
  liveLog: LiveLog;
}) {
  const rerun = useRerunPipeline(assignmentId);
  // Раскрытый этап: выбор пользователя в рамках запуска, иначе — упавший этап.
  const [opened, setOpened] = useState<{ runId: string; code: StageCode | null } | null>(null);
  const openCode = opened && opened.runId === pipeline.id ? opened.code : defaultOpenStage(pipeline);

  const summary = pipelineSummary(pipeline);
  const stages = [...pipeline.stages].sort((a, b) => a.position - b.position);

  return (
    <section
      aria-labelledby="pipeline-title"
      className="flex flex-col gap-4 rounded-xl border border-border bg-card px-6 pt-5 pb-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
        <div className="min-w-0 flex-[1_1_280px]">
          <SectionTitle id="pipeline-title">Сборка и развёртывание на ВМ</SectionTitle>
          <p role="status" className={cn("m-0 mt-1 text-[13px] font-medium", SUMMARY_TONE[summary.tone])}>
            {summary.text}
          </p>
        </div>
        {pipeline.can_rerun && (
          <Button variant="outline" disabled={rerun.isPending} onClick={() => rerun.mutate()}>
            {rerun.isPending ? (
              <Spinner data-icon="inline-start" aria-hidden="true" />
            ) : (
              <RotateCwIcon data-icon="inline-start" aria-hidden="true" />
            )}
            Запустить заново
          </Button>
        )}
      </div>
      <ol className="m-0 flex list-none flex-col gap-1.5 p-0" aria-label="Этапы пайплайна">
        {stages.map((stage) => (
          <StageRow
            key={stage.code}
            assignmentId={assignmentId}
            stage={stage}
            open={openCode === stage.code}
            liveLines={liveLog[stage.code]}
            onToggle={() =>
              setOpened({ runId: pipeline.id, code: openCode === stage.code ? null : stage.code })
            }
          />
        ))}
      </ol>
      {pipeline.status === "failed" && (
        <Alert variant="destructive" className="text-sm">
          Решение не развернулось, поэтому работа пока не ушла на проверку. Исправьте ошибку в репозитории и
          запустите сборку заново.
        </Alert>
      )}
    </section>
  );
}
