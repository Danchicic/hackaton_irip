import { RotateCwIcon } from "lucide-react"
import { cn } from "cn"

import { EvidenceList, toEvidenceList } from "@/entities/evidence"
import { Button } from "@/shared/ui/button"
import { Spinner } from "@/shared/ui/spinner"

import type { LiveTurn } from "../model/live-turns"
import type { ChatMessage } from "../model/types"
import { RichText } from "./rich-text"
import { RunSteps } from "./run-steps"

export type ChatVariant = "compact" | "comfortable"

/** Размеры пузырей по макету: экран 7 (`compact`) и экран 3 (`comfortable`). */
const BUBBLE = {
  compact: { pad: "px-3.5 py-2.5", teacher: "max-w-[85%]", assistant: "max-w-[90%]" },
  comfortable: { pad: "px-4 py-3", teacher: "max-w-[80%]", assistant: "max-w-[85%]" },
} as const

export function TeacherBubble({
  text,
  variant,
  pending = false,
}: {
  text: string
  variant: ChatVariant
  pending?: boolean
}) {
  const size = BUBBLE[variant]
  return (
    <div
      data-slot="chat-message"
      data-role="teacher"
      className={cn(
        "self-end rounded-[14px_14px_4px_14px] bg-primary break-words whitespace-pre-line text-primary-foreground",
        size.pad,
        size.teacher,
        pending && "opacity-80"
      )}
    >
      <span className="sr-only">Вы: </span>
      {text}
    </div>
  )
}

function AssistantShell({
  variant,
  children,
  busy = false,
}: {
  variant: ChatVariant
  children: React.ReactNode
  busy?: boolean
}) {
  const size = BUBBLE[variant]
  return (
    <div
      data-slot="chat-message"
      data-role="assistant"
      aria-busy={busy || undefined}
      className={cn(
        "flex min-w-0 flex-col gap-2 self-start rounded-[14px_14px_14px_4px] bg-muted break-words",
        size.pad,
        size.assistant
      )}
    >
      <span className="sr-only">Агент: </span>
      {children}
    </div>
  )
}

/** Подтверждения внутри ответа: отделены линией от текста модели. */
function BubbleEvidence({
  evidence,
  onOpenFile,
}: {
  evidence: Parameters<typeof EvidenceList>[0]["items"]
  onOpenFile?: (ref: string) => void
}) {
  if (evidence.length === 0) return null
  return <EvidenceList items={evidence} className="border-t border-border pt-2" onOpenFile={onOpenFile} />
}

function RunNote({ tone, children }: { tone: "warning" | "danger"; children: React.ReactNode }) {
  return (
    <p className={cn("m-0 text-xs font-medium", tone === "danger" ? "text-danger" : "text-warning")}>
      {children}
    </p>
  )
}

/** Ответ агента из истории: текст, подтверждения, свёрнутый ход работы, пометка о неполном ответе. */
export function AssistantMessage({
  message,
  variant,
  footer,
  onOpenFile,
}: {
  message: ChatMessage
  variant: ChatVariant
  footer?: React.ReactNode
  onOpenFile?: (ref: string) => void
}) {
  const evidence = toEvidenceList(message.evidence)
  return (
    <AssistantShell variant={variant}>
      {message.text ? <div><RichText text={message.text} /></div> : null}
      <BubbleEvidence evidence={evidence} onOpenFile={onOpenFile} />
      {message.run_status === "partial" && <RunNote tone="warning">Ответ неполный: агент не всё успел проверить</RunNote>}
      {message.run_status === "failed" && <RunNote tone="danger">Агент не смог завершить ответ</RunNote>}
      <RunSteps steps={message.steps ?? []} live={false} />
      {footer}
    </AssistantShell>
  )
}

/** Ответ, который ещё собирается из событий: шаги, поток текста, ошибка. */
export function LiveAssistantTurn({
  turn,
  variant,
  onOpenFile,
}: {
  turn: LiveTurn
  variant: ChatVariant
  onOpenFile?: (ref: string) => void
}) {
  const running = turn.phase === "running" || turn.phase === "sending"
  if (turn.phase === "send_failed") return null
  const current = [...turn.steps].reverse().find((s) => s.status === "started")
  return (
    <AssistantShell variant={variant} busy={running}>
      {turn.reply ? (
        <div>
          <RichText text={turn.reply} />
        </div>
      ) : running ? (
        <p className="m-0 flex items-center gap-2 text-muted-foreground">
          <Spinner role="img" aria-label="Агент отвечает" className="size-4" />
          {current?.summary || "Агент работает…"}
        </p>
      ) : null}
      <BubbleEvidence evidence={turn.evidence} onOpenFile={onOpenFile} />
      {turn.outcome === "partial" && (
        <RunNote tone="warning">Ответ неполный{turn.partialReason ? `: ${turn.partialReason}` : ""}</RunNote>
      )}
      {turn.error && <RunNote tone="danger">{turn.error.message}</RunNote>}
      {!turn.error && turn.outcome === "failed" && <RunNote tone="danger">Агент не смог ответить</RunNote>}
      <RunSteps steps={turn.steps} live={running} />
    </AssistantShell>
  )
}

/** Ошибка отправки сообщения: текст из Problem Details и «Повторить» с тем же `client_message_id`. */
export function SendFailedNote({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1 self-end text-xs text-danger">
      <span>Не отправлено: {message}</span>
      <Button type="button" variant="ghost" size="sm" onClick={onRetry} className="h-7 px-2">
        <RotateCwIcon data-icon="inline-start" aria-hidden="true" className="size-3.5" />
        Повторить
      </Button>
    </div>
  )
}
