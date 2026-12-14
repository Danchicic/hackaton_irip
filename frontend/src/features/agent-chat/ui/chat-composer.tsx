"use client"

import { useId, useState } from "react"
import { ArrowRightIcon, CornerDownLeftIcon } from "lucide-react"
import { cn } from "cn"

import { Button } from "@/shared/ui/button"
import { Input } from "@/shared/ui/input"

import type { ChatVariant } from "./chat-bubbles"

/** Ограничение `text` в `…ChatMessageCreate` (OpenAPI). */
export const MAX_MESSAGE_LENGTH = 8000

type ChatComposerProps = {
  variant: ChatVariant
  placeholder: string
  disabled?: boolean
  /** Подсказка при блокировке («Агент отвечает…»). */
  disabledReason?: string
  /** Вернуть `true`, если сообщение принято: поле очищается. */
  onSend: (text: string) => boolean
  /** Под полем: переключатель контекста «Методичка + память» (экран 3). */
  footer?: React.ReactNode
}

/**
 * Поле ввода чата. Enter отправляет.
 * - `compact` (экран 7): поле 44px и квадратная синяя кнопка со стрелкой;
 * - `comfortable` (экран 3): поле-«капсула» с иконкой Enter внутри, под ним `footer`.
 */
export function ChatComposer({ variant, placeholder, disabled, disabledReason, onSend, footer }: ChatComposerProps) {
  const [value, setValue] = useState("")
  const inputId = useId()
  const hintId = useId()
  const canSend = !disabled && value.trim().length > 0

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    if (!canSend) return
    if (onSend(value)) setValue("")
  }

  const input = {
    id: inputId,
    value,
    placeholder,
    maxLength: MAX_MESSAGE_LENGTH,
    autoComplete: "off",
    "aria-describedby": disabled && disabledReason ? hintId : undefined,
    onChange: (event: React.ChangeEvent<HTMLInputElement>) => setValue(event.target.value),
  }

  return (
    <form
      onSubmit={submit}
      className={cn(
        "flex flex-col",
        variant === "compact" ? "px-6 pb-6" : "gap-1 px-6 pt-2 pb-3"
      )}
    >
      <label htmlFor={inputId} className="sr-only">
        Сообщение агенту
      </label>
      {variant === "compact" ? (
        <div className="flex gap-2.5">
          <Input {...input} className="flex-1" />
          <Button type="submit" size="icon" aria-label="Отправить" disabled={disabled} className="flex-none">
            <ArrowRightIcon aria-hidden="true" />
          </Button>
        </div>
      ) : (
        <div className="flex items-center gap-1.5 rounded-2xl border border-input bg-card py-1 pr-1.5 pl-4 shadow-[0_1px_3px_rgba(20,23,31,0.06)] focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/25">
          <input
            {...input}
            className="h-11 min-w-0 flex-1 border-0 bg-transparent p-0 text-[15px] text-foreground outline-none placeholder:text-muted-foreground"
          />
          <Button
            type="submit"
            variant="ghost"
            size="icon"
            aria-label="Отправить"
            disabled={!canSend}
            className="flex-none rounded-xl text-muted-foreground hover:text-foreground"
          >
            <CornerDownLeftIcon aria-hidden="true" className="size-5" />
          </Button>
        </div>
      )}
      {disabled && disabledReason && (
        <p id={hintId} aria-live="polite" className="m-0 mt-2 text-xs text-muted-foreground">
          {disabledReason}
        </p>
      )}
      {footer}
    </form>
  )
}
