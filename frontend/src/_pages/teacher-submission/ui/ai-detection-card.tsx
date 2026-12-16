"use client"

import { RotateCwIcon } from "lucide-react"
import { toast } from "sonner"

import {
  AI_EXPLANATION,
  aiDetectionTitle,
  coverageLines,
  dashNote,
  modelText,
  sourceText,
  type AiDetection,
} from "@/entities/ai-detection"
import { getErrorMessage } from "@/shared/api"
import { useTimeZone } from "@/shared/auth"
import { formatDateTime } from "@/shared/lib/date"
import { Button } from "@/shared/ui/button"
import { SectionCard } from "@/shared/ui/section-card"
import { Spinner } from "@/shared/ui/spinner"

import { useRerunAiDetection } from "../api/mutations"
import type { TeacherSubmission } from "../model/metrics"

function Detail({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap gap-x-2">
      <dt className="text-muted-foreground">{label}:</dt>
      <dd className="m-0 min-w-0 break-words">{children}</dd>
    </div>
  )
}

function StateNote({ detection }: { detection: AiDetection }) {
  switch (detection.status) {
    case "pending":
      // A temporary failure is retried automatically; the reason is shown at once, without a number.
      if (detection.reason)
        return (
          <p role="status" className="m-0 mt-2 text-[13px] text-warning">
            Не удалось рассчитать: {detection.reason}. Повторим автоматически.
          </p>
        )
      return (
        <p role="status" className="m-0 mt-2 flex items-center gap-2 text-[13px] text-muted-foreground">
          <Spinner aria-hidden="true" className="size-4" />
          Проверяем работу. Оценка и обратная связь расчёта не ждут.
        </p>
      )
    case "running":
      return (
        <p role="status" className="m-0 mt-2 flex items-center gap-2 text-[13px] text-muted-foreground">
          <Spinner aria-hidden="true" className="size-4" />
          Проверяем работу. Оценка и обратная связь расчёта не ждут.
        </p>
      )
    case "partial":
      return (
        <p className="m-0 mt-2 text-[13px] text-warning">
          Проверено частично{detection.reason ? `: ${detection.reason}` : ""}
        </p>
      )
    case "failed":
      return (
        <p className="m-0 mt-2 text-[13px] text-danger">
          Проверка недоступна{detection.reason ? `: ${detection.reason}` : ""}
        </p>
      )
    case "insufficient_data":
    case "unsupported_language":
      return detection.reason ? <p className="m-0 mt-2 text-[13px] text-muted-foreground">{detection.reason}</p> : null
    case "not_applicable":
    case "disabled":
    case "not_checked":
      return (
        <p className="m-0 mt-2 text-[13px] text-muted-foreground">{detection.reason ?? dashNote(detection.status)}</p>
      )
    default:
      return null
  }
}

/**
 * Блок «Вероятность ИИ-генерации» экрана 7: источник, модель, охват и причина ограничений.
 * Отдельно от сходства с чужими работами; виден только преподавателю и на оценку не влияет.
 */
export function AiDetectionCard({ submission }: { submission: TeacherSubmission }) {
  const timeZone = useTimeZone()
  const detection = submission.ai_detection
  const rerun = useRerunAiDetection(submission.id, submission.assignment.id)
  const restart = () =>
    rerun.mutate(undefined, {
      onSuccess: () => toast.success("Расчёт запущен заново"),
      onError: (error) => toast.error(getErrorMessage(error)),
    })
  const source = sourceText(detection)
  const model = modelText(detection)
  const coverage = coverageLines(detection)
  const showRerun = detection.can_rerun && (detection.status === "failed" || detection.status === "not_checked")

  return (
    <SectionCard title={aiDetectionTitle(detection)} className="pb-5">
      <p className="m-0 mt-1 text-[13px] text-muted-foreground">{AI_EXPLANATION}</p>
      <StateNote detection={detection} />
      {(source || model || coverage.length > 0 || detection.checked_at) && (
        <dl className="m-0 mt-3 flex flex-col gap-1 text-[13px]">
          {source && <Detail label="Источник">{source}</Detail>}
          {model && <Detail label="Модель">{model}</Detail>}
          {coverage.length > 0 && (
            <Detail label="Охват">
              <ul className="m-0 flex list-none flex-col gap-0.5 p-0">
                {coverage.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </Detail>
          )}
          {detection.checked_at && (
            <Detail label="Проверено">{formatDateTime(detection.checked_at, timeZone)}</Detail>
          )}
          {detection.input_fingerprint && (
            <Detail label="Отпечаток входа">
              <code className="text-xs" title={detection.input_fingerprint}>
                {detection.input_fingerprint.slice(0, 12)}
              </code>
            </Detail>
          )}
        </dl>
      )}
      {showRerun && (
        <Button type="button" variant="outline" size="sm" className="mt-3" onClick={restart} disabled={rerun.isPending}>
          <RotateCwIcon data-icon="inline-start" aria-hidden="true" />
          {detection.status === "failed" ? "Повторить расчёт" : "Рассчитать"}
        </Button>
      )}
    </SectionCard>
  )
}
