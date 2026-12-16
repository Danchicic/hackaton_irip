"use client"

import { useLayoutEffect, useRef, useState } from "react"
import { cn } from "cn"

import { getErrorMessage } from "@/shared/api"
import type { WsEvent } from "@/shared/ws"
import { Button } from "@/shared/ui/button"
import { Skeleton } from "@/shared/ui/skeleton"
import { SectionTitle } from "@/shared/ui/page"

import type { DraftUpdatedEvent } from "../model/use-agent-chat"
import { useAgentChat } from "../model/use-agent-chat"
import type { AgentChatAdapter, ChatMessage, SandboxRestStatus } from "../model/types"
import { AssistantMessage, LiveAssistantTurn, SendFailedNote, TeacherBubble, type ChatVariant } from "./chat-bubbles"
import { ChatComposer } from "./chat-composer"
import { describeSandbox, SandboxStatusLine } from "./sandbox-status-line"

export type AgentChatProps = {
  /** Источник данных: `submissionChatAdapter(sid)` или `assignmentDraftChatAdapter(id, context)`. */
  adapter: AgentChatAdapter
  /** «Чат с агентом» (экран 7) или «Чат с ИИ» (экран 3). */
  title?: React.ReactNode
  /** Строка под заголовком: «Агент отвечает по документу …». Для GitHub используйте `sandboxStatus`. */
  subtitle?: React.ReactNode
  /** Справа от заголовка: кнопки, переключатели. */
  headerActions?: React.ReactNode
  /**
   * Статус ВМ из REST (`TeacherSubmission.sandbox_status`). Если задан (в том числе `null`),
   * под заголовком показывается строка ВМ, а события `sandbox.status` обновляют её на лету.
   */
  sandboxStatus?: SandboxRestStatus | null
  placeholder?: string
  /** `compact` — экран 7 (колонка справа), `comfortable` — экран 3 (основная колонка). */
  variant?: ChatVariant
  /** Подсказки-запросы для пустого чата: по клику отправляются агенту. */
  suggestions?: readonly string[]
  /** Текст пустого чата вместо стандартного. */
  emptyState?: React.ReactNode
  /** Под полем ввода: переключатель контекста «Методичка + память». */
  composerFooter?: React.ReactNode
  /** Дополнение к ответу ассистента из истории (например, «Утвердить сценарий» по `message.draft`). */
  renderMessageFooter?: (message: ChatMessage) => React.ReactNode
  /** Открыть файл подтверждения (`app/server.py:40-52`) в коде проверенной версии: ссылки в ответах агента. */
  onOpenFile?: (ref: string) => void
  /** Все события канала `chat:{chat_id}`. */
  onEvent?: (event: WsEvent) => void
  /** `draft.updated`: перечитайте черновик задания. */
  onDraftUpdated?: (data: DraftUpdatedEvent) => void
  /** Ответ закончен (`run.finished`), история перечитана. */
  onRunFinished?: (event: WsEvent) => void
  /** Классы области сообщений (высота прокрутки). */
  bodyClassName?: string
  className?: string
}

const DEFAULT_PLACEHOLDER = "Напишите сообщение…"

function HistorySkeleton() {
  return (
    <div aria-hidden="true" className="flex flex-col gap-3">
      <Skeleton className="h-10 w-3/5 self-end rounded-[14px]" />
      <Skeleton className="h-16 w-4/5 rounded-[14px]" />
    </div>
  )
}

/**
 * Чат с агентом: история, живой ответ (`message.delta`), ход работы (`run.step`),
 * подтверждения отдельно от текста, статус ВМ (`sandbox.status`).
 * Эндпоинты — в адаптере; шапка, подсказки и переключатели — слотами.
 */
export function AgentChat({
  adapter,
  title = "Чат с агентом",
  subtitle,
  headerActions,
  sandboxStatus,
  placeholder = DEFAULT_PLACEHOLDER,
  variant = "compact",
  suggestions,
  emptyState,
  composerFooter,
  renderMessageFooter,
  onOpenFile,
  onEvent,
  onDraftUpdated,
  onRunFinished,
  bodyClassName,
  className,
}: AgentChatProps) {
  const chat = useAgentChat({ adapter, onEvent, onDraftUpdated, onRunFinished })
  const { history, timeline, busy } = chat

  // событие `sandbox.status` новее REST, пока REST-статус не изменился (его перечитывает страница)
  const [live, setLive] = useState({ event: chat.sandboxEvent, basis: sandboxStatus })
  if (live.event !== chat.sandboxEvent) setLive({ event: chat.sandboxEvent, basis: sandboxStatus })
  const sandboxView =
    sandboxStatus === undefined
      ? null
      : live.event !== null && live.basis === sandboxStatus
        ? describeSandbox({ source: "event", value: live.event })
        : describeSandbox({ source: "rest", value: sandboxStatus })

  // прокрутка к последнему сообщению, если пользователь не листает историю выше
  const bodyRef = useRef<HTMLDivElement>(null)
  const stickRef = useRef(true)
  useLayoutEffect(() => {
    const body = bodyRef.current
    if (body && stickRef.current) body.scrollTop = body.scrollHeight
  }, [timeline])

  const sendDisabled = history.isPending || history.isError || busy
  const comfortable = variant === "comfortable"

  return (
    <section
      aria-label={typeof title === "string" ? title : "Чат с агентом"}
      data-slot="agent-chat"
      className={cn("flex min-w-0 flex-col rounded-xl border border-border bg-card", className)}
    >
      <div
        className={cn(
          "border-b border-border-subtle px-6",
          comfortable ? "py-5" : "pt-5 pb-4"
        )}
      >
        <div className="flex items-center justify-between gap-3">
          <SectionTitle>{title}</SectionTitle>
          {headerActions}
        </div>
        {sandboxView && <SandboxStatusLine view={sandboxView} className="mt-1.5" />}
        {subtitle && <p className="m-0 mt-1.5 text-[13px] text-muted-foreground">{subtitle}</p>}
      </div>

      <div
        ref={bodyRef}
        role="log"
        aria-label="Сообщения"
        aria-busy={busy || undefined}
        tabIndex={0}
        onScroll={(event) => {
          const el = event.currentTarget
          stickRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48
        }}
        className={cn(
          "flex flex-col overflow-y-auto outline-none focus-visible:ring-3 focus-visible:ring-ring/25",
          comfortable ? "max-h-[560px] gap-4 p-6" : "max-h-[520px] gap-3 px-6 py-5",
          bodyClassName
        )}
      >
        {history.isPending ? (
          <HistorySkeleton />
        ) : history.isError ? (
          <div role="alert" className="flex flex-col items-start gap-2 text-[13px]">
            <span className="text-danger">Не удалось загрузить чат: {getErrorMessage(history.error)}</span>
            <Button type="button" variant="outline" size="sm" onClick={() => void history.refetch()}>
              Повторить
            </Button>
          </div>
        ) : timeline.length === 0 ? (
          <div className="flex flex-col gap-3">
            <div className="text-[13px] text-muted-foreground">
              {emptyState ?? "Сообщений пока нет. Спросите агента о работе — он ответит со ссылками на факты."}
            </div>
            {suggestions && suggestions.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {suggestions.map((text) => (
                  <Button
                    key={text}
                    type="button"
                    variant="outline"
                    size="sm"
                    className="h-auto min-h-9 max-w-full py-1.5 text-left whitespace-normal"
                    disabled={sendDisabled}
                    onClick={() => chat.send(text)}
                  >
                    {text}
                  </Button>
                ))}
              </div>
            )}
          </div>
        ) : (
          timeline.map((item) => {
            if (item.kind === "message") {
              const { message } = item
              return message.role === "teacher" ? (
                <TeacherBubble key={item.key} text={message.text} variant={variant} />
              ) : (
                <AssistantMessage
                  key={item.key}
                  message={message}
                  variant={variant}
                  footer={renderMessageFooter?.(message)}
                  onOpenFile={onOpenFile}
                />
              )
            }
            const { turn } = item
            return (
              <div key={item.key} className="contents">
                {item.showTeacher && turn.text !== null && (
                  <TeacherBubble text={turn.text} variant={variant} pending={turn.phase === "sending"} />
                )}
                {turn.phase === "send_failed" ? (
                  <SendFailedNote message={turn.error?.message ?? ""} onRetry={() => chat.retry(turn.key)} />
                ) : (
                  <LiveAssistantTurn turn={turn} variant={variant} onOpenFile={onOpenFile} />
                )}
              </div>
            )
          })
        )}
      </div>

      <ChatComposer
        variant={variant}
        placeholder={placeholder}
        disabled={sendDisabled}
        disabledReason={busy ? "Агент отвечает…" : undefined}
        onSend={chat.send}
        footer={composerFooter}
      />
    </section>
  )
}
