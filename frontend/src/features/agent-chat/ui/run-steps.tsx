import { CheckIcon, XIcon } from "lucide-react"
import { cn } from "cn"

import { formatCount } from "@/shared/lib/plural"
import { Spinner } from "@/shared/ui/spinner"

import type { ChatStep } from "../model/types"

const STEP_FORMS = ["шаг", "шага", "шагов"] as const

function stepLabel(step: ChatStep): string {
  return step.summary || step.tool || step.node || "Шаг"
}

function StepIcon({ status, live }: { status: string; live: boolean }) {
  if (status === "failed") return <XIcon aria-label="Ошибка" className="size-3.5 text-danger" />
  if (status === "started" && live) return <Spinner role="img" aria-label="Выполняется" className="size-3.5" />
  return <CheckIcon aria-label="Готово" className="size-3.5 text-success" />
}

/** Список шагов «хода работы»: что агент делал (инструмент, статус, краткое описание). */
function StepList({ steps, live }: { steps: readonly ChatStep[]; live: boolean }) {
  return (
    <ol className="m-0 flex list-none flex-col gap-1 p-0">
      {steps.map((step, index) => (
        <li key={index} className="flex items-start gap-2 text-xs text-muted-foreground">
          <span className="mt-0.5 flex flex-none">
            <StepIcon status={step.status} live={live} />
          </span>
          <span className={cn("min-w-0", step.status === "failed" && "text-danger")}>{stepLabel(step)}</span>
        </li>
      ))}
    </ol>
  )
}

/**
 * Ход работы агента. Во время ответа — открытый живой список,
 * в истории — свёрнутый блок «Ход работы · N шагов».
 */
export function RunSteps({ steps, live }: { steps: readonly ChatStep[]; live: boolean }) {
  if (steps.length === 0) return null
  if (live) return <StepList steps={steps} live />
  return (
    <details className="group text-xs">
      <summary className="cursor-pointer list-none font-medium text-muted-foreground select-none hover:text-foreground [&::-webkit-details-marker]:hidden">
        <span className="underline-offset-2 group-open:underline">Ход работы</span> ·{" "}
        {formatCount(steps.length, STEP_FORMS)}
      </summary>
      <div className="mt-1.5">
        <StepList steps={steps} live={false} />
      </div>
    </details>
  )
}
