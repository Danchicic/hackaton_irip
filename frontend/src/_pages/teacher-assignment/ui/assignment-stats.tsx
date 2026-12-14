import { Progress } from "@/shared/ui/progress"
import type { ApiSchema } from "@/shared/api"

type Counters = ApiSchema<"AssignmentCounters">

function Stat({
  label,
  value,
  total,
  tone,
}: {
  label: string
  value: number
  total: number
  tone: "primary" | "warning" | "success"
}) {
  const percent = total > 0 ? Math.round((value / total) * 100) : 0
  return (
    <div className="rounded-xl border border-border bg-card px-5 py-4">
      <dt className="text-[13px] text-muted-foreground">{label}</dt>
      <dd className="m-0 mt-0.5 text-2xl leading-normal font-bold">
        {value} <span className="text-sm font-normal text-muted-foreground">из {total}</span>
      </dd>
      <dd className="m-0 mt-3">
        <Progress value={percent} tone={tone} aria-label={label} aria-valuetext={`${value} из ${total}`} />
      </dd>
    </div>
  )
}

/** Карточки «Сдано / Ждут оценки / Оценено» с полосами прогресса (экран 6). */
export function AssignmentStats({ counters }: { counters: Counters }) {
  return (
    <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-4">
      <Stat label="Сдано" value={counters.submitted} total={counters.total_students} tone="primary" />
      <Stat label="Ждут оценки" value={counters.awaiting_grade} total={counters.submitted} tone="warning" />
      <Stat label="Оценено" value={counters.graded} total={counters.submitted} tone="success" />
    </dl>
  )
}
