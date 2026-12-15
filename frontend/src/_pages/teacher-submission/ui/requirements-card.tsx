"use client"

import { useId, useState } from "react"
import { CheckIcon, CircleIcon, FileSearchIcon, MinusIcon, RotateCwIcon, XIcon } from "lucide-react"
import { toast } from "sonner"
import { cn } from "cn"

import { EvidenceList, toEvidenceList } from "@/entities/evidence"
import { getErrorMessage } from "@/shared/api"
import { Alert, AlertDescription, AlertTitle } from "@/shared/ui/alert"
import { Button } from "@/shared/ui/button"
import { SectionCard } from "@/shared/ui/section-card"
import { Spinner } from "@/shared/ui/spinner"

import { useRerunReview } from "../api/mutations"
import type { RequirementCheck, TeacherSubmission } from "../model/metrics"
import { useOpenSource } from "./source-viewer"

function StatusIcon({ status }: { status: RequirementCheck["status"] }) {
  const common = "mt-0.5 size-[18px] flex-none"
  switch (status) {
    case "passed":
      return <CheckIcon role="img" aria-label="Пройдено" strokeWidth={2.4} className={cn(common, "text-success")} />
    case "failed":
      return <XIcon role="img" aria-label="Не пройдено" strokeWidth={2.4} className={cn(common, "text-danger")} />
    case "not_checked":
      return <MinusIcon role="img" aria-label="Не проверено" strokeWidth={2.4} className={cn(common, "text-warning-strong")} />
    default:
      return <CircleIcon role="img" aria-label="Ещё не проверено" className={cn(common, "p-0.5 text-input")} />
  }
}

/** «Не пройдено · фактическое покрытие 58 %»: метку не дублируем, если она уже есть в пояснении. */
function statusLine(label: string, explanation: string | null): string {
  if (!explanation) return label
  return explanation.toLowerCase().startsWith(label.toLowerCase()) ? explanation : `${label} · ${explanation}`
}

type CheckItem = Pick<RequirementCheck, "text" | "status" | "explanation" | "evidence">

function RequirementItem({ item }: { item: CheckItem }) {
  const openSource = useOpenSource()
  const [open, setOpen] = useState(false)
  const panelId = useId()
  const evidence = toEvidenceList(item.evidence)
  const failed = item.status === "failed"
  const notChecked = item.status === "not_checked"
  return (
    <li className="flex items-start gap-3 border-b border-border-subtle py-2.5 last:border-b-0">
      <StatusIcon status={item.status} />
      <div className="min-w-0 flex-1">
        <span className={cn(failed && "font-semibold")}>{item.text}</span>
        {(failed || notChecked) && (
          <span className={cn("block text-[13px]", failed ? "text-danger" : "text-warning")}>
            {statusLine(failed ? "Не пройдено" : "Не проверено", item.explanation)}
          </span>
        )}
        {open && (
          <div id={panelId} className="mt-2 flex flex-col gap-2 text-[13px]">
            {item.explanation && !failed && !notChecked && <p className="m-0 text-muted-foreground">{item.explanation}</p>}
            <EvidenceList items={evidence} onOpenFile={openSource} />
          </div>
        )}
      </div>
      {evidence.length > 0 && (
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          aria-expanded={open}
          aria-controls={open ? panelId : undefined}
          aria-label={`${open ? "Скрыть" : "Показать"} подтверждения: ${item.text}`}
          title="Подтверждения"
          onClick={() => setOpen((v) => !v)}
          className="-my-1.5 flex-none text-muted-foreground hover:text-primary aria-expanded:text-primary"
        >
          <FileSearchIcon aria-hidden="true" />
        </Button>
      )}
    </li>
  )
}

function ReviewNotice({ submission }: { submission: TeacherSubmission }) {
  const { review, attempt } = submission
  const rerun = useRerunReview(submission.id)
  const restart = () =>
    rerun.mutate(undefined, {
      onSuccess: () => toast.success("Проверка запущена заново"),
      onError: (error) => toast.error(getErrorMessage(error)),
    })

  if (attempt.status === "deploying") {
    return <Notice>Проект разворачивается. Проверка начнётся после развёртывания.</Notice>
  }
  if (attempt.status === "deploy_failed") {
    return (
      <Alert variant="destructive" className="mt-3">
        <AlertTitle>Проект не удалось развернуть</AlertTitle>
        <AlertDescription>Автоматическая проверка недоступна. Оценку можно поставить по итогам защиты.</AlertDescription>
      </Alert>
    )
  }
  if (!review || review.status === "queued" || review.status === "running") {
    return (
      <Notice>
        <Spinner aria-hidden="true" className="size-4" />
        Агент проверяет работу…
      </Notice>
    )
  }
  if (review.status === "failed") {
    return (
      <Alert variant="destructive" className="mt-3">
        <AlertTitle>Автоматическая проверка не удалась</AlertTitle>
        <AlertDescription>
          <p className="m-0">{review.error || "Агент не смог завершить проверку."} Оценку можно поставить вручную.</p>
          <Button type="button" variant="outline" size="sm" className="mt-2" onClick={restart} disabled={rerun.isPending}>
            <RotateCwIcon data-icon="inline-start" aria-hidden="true" />
            Проверить заново
          </Button>
        </AlertDescription>
      </Alert>
    )
  }
  return (
    <>
      {review.status === "partial" && (
        <p className="m-0 mt-2 text-[13px] text-warning">
          Проверка завершена частично{review.partial_reason ? `: ${review.partial_reason}` : ""}
        </p>
      )}
      {review.teacher_summary && <p className="m-0 mt-2 text-muted-foreground">{review.teacher_summary}</p>}
    </>
  )
}

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <p role="status" className="m-0 mt-2 flex items-center gap-2 text-[13px] text-muted-foreground">
      {children}
    </p>
  )
}

/** Утверждённые сценарии проверок, выполненные ReviewAgent на этой сдаче, — отдельно от требований. */
function ScenarioChecks({ submission }: { submission: TeacherSubmission }) {
  if (submission.scenarios.length === 0) return null
  return (
    <section aria-label="Сохранённые проверки" className="mt-4 border-t border-border-subtle pt-3">
      <h3 className="m-0 text-sm font-semibold">Сохранённые проверки</h3>
      <p className="m-0 mt-0.5 text-[13px] text-muted-foreground">
        Сценарии, которые вы утвердили для задания: агент выполнил их на этой сдаче. Студент их не видит.
      </p>
      <ul className="m-0 mt-1 flex list-none flex-col p-0">
        {submission.scenarios.map((item, index) => (
          <RequirementItem key={item.scenario_id ?? index} item={{ ...item, text: item.title }} />
        ))}
      </ul>
    </section>
  )
}

/** «Прохождение требований»: результат ReviewAgent по каждому требованию с пояснением и подтверждениями. */
export function RequirementsCard({ submission }: { submission: TeacherSubmission }) {
  return (
    <SectionCard title="Прохождение требований" className="pb-3">
      <ReviewNotice submission={submission} />
      {submission.requirements.length > 0 && (
        <ul className="m-0 mt-2 flex list-none flex-col p-0">
          {[...submission.requirements]
            .sort((a, b) => a.position - b.position)
            .map((item) => (
              <RequirementItem key={item.requirement_id} item={item} />
            ))}
        </ul>
      )}
      <ScenarioChecks submission={submission} />
    </SectionCard>
  )
}
