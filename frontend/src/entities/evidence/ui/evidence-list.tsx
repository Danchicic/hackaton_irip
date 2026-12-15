import { cn } from "cn"

import { EVIDENCE_KIND_LABEL, formatEvidenceRef, type Evidence } from "../model/evidence"

type EvidenceListProps = {
  items: readonly Evidence[]
  /** Подпись над списком. Факты визуально отделены от выводов ИИ (`docs/frontend/prd.md`, раздел 8). */
  title?: React.ReactNode
  className?: string
  /** Открыть файл подтверждения в коде проверенной версии (ссылка `path:12-20`). */
  onOpenFile?: (ref: string) => void
}

/**
 * Подтверждения от инструментов: тип источника, ссылка моноширинным шрифтом
 * и фрагмент (вывод теста, строки кода, журнал) в тёмном код-блоке.
 */
function EvidenceList({ items, title = "Факты от инструментов", className, onOpenFile }: EvidenceListProps) {
  if (items.length === 0) return null
  return (
    <div data-slot="evidence-list" className={cn("flex flex-col gap-2", className)}>
      {title && <div className="text-xs font-medium text-muted-foreground">{title}</div>}
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {items.map((item, index) => {
          const ref = formatEvidenceRef(item.ref)
          return (
            <li key={item.id || index} className="min-w-0">
              <div className="flex min-w-0 items-baseline gap-2 text-xs">
                <span className="flex-none font-semibold text-muted-foreground">
                  {EVIDENCE_KIND_LABEL[item.kind]}
                </span>
                {ref && onOpenFile && item.kind === "file" && typeof item.ref === "string" ? (
                  <button
                    type="button"
                    title="Открыть в коде проверенной версии"
                    onClick={() => onOpenFile(item.ref as string)}
                    className="min-w-0 cursor-pointer border-0 bg-transparent p-0 text-left font-mono break-all text-primary hover:underline focus-visible:underline"
                  >
                    {ref}
                  </button>
                ) : (
                  ref && <span className="min-w-0 font-mono break-all text-foreground">{ref}</span>
                )}
              </div>
              {item.excerpt && (
                <pre className="mt-1 mb-0 max-h-48 overflow-auto rounded-md bg-code px-3 py-2 font-mono text-xs leading-normal whitespace-pre-wrap text-code-foreground">
                  {item.excerpt}
                </pre>
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

export { EvidenceList, type EvidenceListProps }
