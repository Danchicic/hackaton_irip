import { cn } from "cn"

import type { MetricTone, MetricView } from "../model/metrics"

const BORDER: Record<MetricTone, string> = {
  success: "border-success",
  warning: "border-warning-strong",
  danger: "border-danger",
  neutral: "border-border",
}

const CAPTION: Record<MetricTone, string> = {
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
  neutral: "text-muted-foreground",
}

/**
 * Три карточки сигналов экрана 7 с цветной рамкой. Дубликат и ИИ-генерация — сигналы,
 * а не доказательство нарушения (`docs/frontend/prd.md`, раздел 8).
 */
export function MetricCards({ items }: { items: readonly MetricView[] }) {
  return (
    <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(170px,1fr))] gap-4">
      {items.map((item) => (
        <div key={item.label} className={cn("rounded-xl border-2 bg-card px-[19px] py-[15px]", BORDER[item.tone])}>
          <dt className="text-[13px] text-muted-foreground">{item.label}</dt>
          <dd className="m-0 mt-0.5 text-[28px] leading-normal font-bold">
            {item.value}
            {item.suffix && <span className="ml-1.5 text-sm font-normal text-muted-foreground">{item.suffix}</span>}
          </dd>
          {item.caption && (
            <dd className={cn("m-0 mt-0.5 text-xs font-medium", CAPTION[item.tone])}>{item.caption}</dd>
          )}
        </div>
      ))}
    </dl>
  )
}
