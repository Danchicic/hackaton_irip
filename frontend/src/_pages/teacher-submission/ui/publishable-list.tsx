"use client"

import { EyeIcon, EyeOffIcon } from "lucide-react"

import { Button } from "@/shared/ui/button"

export type PublishableItem = {
  id: string
  text: string
  /** Серая строка под текстом: «Основание: …», «Требование: …». */
  notes: string[]
  visible: boolean
  /** Под текстом пункта: подтверждения, форма правки. */
  extra?: React.ReactNode
  /** Справа от пункта: действия только с этим пунктом. */
  actions?: React.ReactNode
}

type PublishableListProps = {
  items: readonly PublishableItem[]
  /** Подписи для состояний видимости. */
  hints: { hidden: string; shown: string; partial: (shown: number, total: number) => string }
  /** Что публикуем — для доступной подписи кнопки. */
  noun: string
  onToggle: (visible: boolean) => void
  pending: boolean
  empty: React.ReactNode
  /** Под списком: «Сгенерировать ещё». */
  footer?: React.ReactNode
}

/**
 * Вкладки «Вопросы по работе студента» и «Замечания студенту»: подсказка о видимости,
 * кнопка «Показать студенту» / «Скрыть от студента» и нумерованный список (экран 7).
 */
export function PublishableList({ items, hints, noun, onToggle, pending, empty, footer }: PublishableListProps) {
  const shownCount = items.filter((item) => item.visible).length
  const allShown = items.length > 0 && shownCount === items.length
  const hint = allShown ? hints.shown : shownCount > 0 ? hints.partial(shownCount, items.length) : hints.hidden

  return (
    <div className="pt-4">
      {items.length === 0 ? (
        empty
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
            <p role="status" className="m-0 min-w-0 flex-[1_1_260px] text-[13px] text-muted-foreground">
              {hint}
            </p>
            <Button
              type="button"
              variant={allShown ? "outline" : "default"}
              aria-pressed={allShown}
              aria-label={allShown ? `Скрыть ${noun} от студента` : `Показать ${noun} студенту`}
              disabled={pending}
              onClick={() => onToggle(!allShown)}
              className="px-4"
            >
              {allShown ? <EyeOffIcon data-icon="inline-start" aria-hidden="true" /> : <EyeIcon data-icon="inline-start" aria-hidden="true" />}
              {allShown ? "Скрыть от студента" : "Показать студенту"}
            </Button>
          </div>
          <ol className="m-0 mt-3 flex list-none flex-col p-0">
            {items.map((item, index) => (
              <li key={item.id} className="flex gap-3 border-b border-border-subtle py-3 last:border-b-0">
                <span className="w-4 flex-none text-[13px] text-muted-foreground">{index + 1}</span>
                <div className="min-w-0 flex-1">
                  <div className="whitespace-pre-line">{item.text}</div>
                  {item.notes.map((note) => (
                    <div key={note} className="mt-0.5 text-xs text-muted-foreground">
                      {note}
                    </div>
                  ))}
                  {item.extra}
                </div>
                {item.actions && <div className="flex flex-none items-start gap-1">{item.actions}</div>}
              </li>
            ))}
          </ol>
        </>
      )}
      {footer}
    </div>
  )
}
