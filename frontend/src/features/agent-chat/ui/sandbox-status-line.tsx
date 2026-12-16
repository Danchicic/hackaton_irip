import { cn } from "cn"

import type { SandboxEventStatus, SandboxRestStatus } from "../model/types"

type Tone = "success" | "warning" | "danger" | "neutral"

const DOT: Record<Tone, string> = {
  success: "bg-success",
  warning: "bg-warning-strong",
  danger: "bg-danger",
  neutral: "bg-input",
}

type View = { tone: Tone; text: string }

/**
 * Статусы приходят из двух мест с разным смыслом `ready`:
 * REST `SandboxStatus` (`ready` — ВМ поднята, проект ещё не развёрнут; `deployed` — развёрнут)
 * и событие `sandbox.status` (`ready` — можно работать).
 */
export function describeSandbox(
  status: { source: "rest"; value: SandboxRestStatus | null } | { source: "event"; value: SandboxEventStatus }
): View {
  if (status.source === "event") {
    switch (status.value) {
      case "provisioning":
        return { tone: "warning", text: "Запускаем виртуальную машину…" }
      case "deploying":
        return { tone: "warning", text: "Виртуальная машина запущена · разворачиваем репозиторий…" }
      case "ready":
        return { tone: "success", text: "Виртуальная машина запущена · репозиторий развёрнут" }
      case "failed":
        return { tone: "danger", text: "Не удалось запустить виртуальную машину" }
    }
  }
  switch (status.value) {
    case "provisioning":
      return { tone: "warning", text: "Запускаем виртуальную машину…" }
    case "ready":
      return { tone: "warning", text: "Виртуальная машина запущена · репозиторий разворачивается" }
    case "deployed":
      return { tone: "success", text: "Виртуальная машина запущена · репозиторий развёрнут" }
    case "stopped":
      return { tone: "neutral", text: "Виртуальная машина остановлена · агент запустит работу по вашей просьбе" }
    case "failed":
      return { tone: "danger", text: "Не удалось запустить виртуальную машину" }
    default:
      return { tone: "neutral", text: "Работа не запущена · агент запустит её по вашей просьбе" }
  }
}

/** Строка под заголовком чата: цветная точка и состояние ВМ (экран 7, сдача GitHub). */
export function SandboxStatusLine({ view, className }: { view: View; className?: string }) {
  return (
    <p
      role="status"
      className={cn("m-0 flex items-center gap-2 text-[13px] text-muted-foreground", className)}
    >
      <span aria-hidden="true" className={cn("size-2 flex-none rounded-full", DOT[view.tone])} />
      {view.text}
    </p>
  )
}
