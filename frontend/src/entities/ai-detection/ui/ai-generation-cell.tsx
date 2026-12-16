import { cn } from "cn"

import { aiGenerationCell, type AiGenerationStatus } from "../model/ai-detection"

/**
 * Ячейка «ИИ-генерация» таблицы студентов: процент (настоящий `0 %` тоже число) или состояние расчёта.
 * Сигнал только для преподавателя, на оценку не влияет.
 */
export function AiGenerationCell({ status, percent }: { status: AiGenerationStatus; percent: number | null }) {
  const cell = aiGenerationCell(status, percent)
  return (
    <span className={cn(cell.muted && "text-muted-foreground")}>
      {cell.text}
      {cell.partial && <span className="ml-1.5 text-xs text-warning">частично</span>}
    </span>
  )
}
