"use client"

import { cn } from "cn"

type CodeLinesProps = {
  content: string
  /** Подсвеченный диапазон строк (включительно). */
  start: number | null
  end: number | null
  /** Показывать только подсвеченные строки и `context` строк вокруг. */
  context?: number
  className?: string
}

/** Первая подсвеченная строка — в центр области прокрутки (в jsdom `scrollIntoView` нет). */
function scrollToRow(row: HTMLTableRowElement | null) {
  row?.scrollIntoView?.({ block: "center" })
}

/** Код с номерами строк; диапазон из подтверждения или совпадения подсвечен. */
export function CodeLines({ content, start, end, context, className }: CodeLinesProps) {
  const lines = content.split("\n")
  if (lines.at(-1) === "") lines.pop()
  const last = end ?? start
  const marked = (n: number) => start !== null && last !== null && n >= start && n <= last
  const from = context !== undefined && start !== null ? Math.max(1, start - context) : 1
  const to = context !== undefined && last !== null ? Math.min(lines.length, last + context) : lines.length
  return (
    <div className={cn("overflow-auto bg-code", className)}>
      <table className="w-full border-collapse font-mono text-xs leading-5 text-code-foreground">
        <tbody>
          {lines.slice(from - 1, to).map((line, index) => {
            const n = from + index
            const isMarked = marked(n)
            return (
              <tr
                key={n}
                ref={isMarked && n === start && context === undefined ? scrollToRow : undefined}
                data-marked={isMarked || undefined}
                className="data-[marked]:bg-warning/25"
              >
                <td className="w-12 pr-3 pl-4 text-right align-top text-code-foreground/50 select-none">{n}</td>
                <td className="pr-4 whitespace-pre-wrap break-all">{line || " "}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
