"use client"

import type { ApiSchema } from "@/shared/api"
import { formatCount, WORDS } from "@/shared/lib/plural"
import { SectionCard } from "@/shared/ui/section-card"

type Requirement = ApiSchema<"Requirement">

const SOURCE_LABELS: Record<Requirement["sources"][number]["kind"], string> = {
  methodology: "Методичка",
  memory: "Правило дисциплины",
  chat: "Чат",
  manual: "Вручную",
  profile: "Ваш подход",
}

/** «Методичка · 3. Требования», «Правило дисциплины: «…»». */
function sourceText(requirement: Requirement): string | null {
  const parts = requirement.sources.map((s) => s.label || SOURCE_LABELS[s.kind])
  return parts.length ? [...new Set(parts)].join(" · ") : null
}

/** Критерии опубликованной версии с источниками: по ним идёт проверка сдач. */
export function AssignmentCriteria({ requirements }: { requirements: readonly Requirement[] }) {
  return (
    <SectionCard title="Критерии проверки" aside={formatCount(requirements.length, WORDS.item)}>
      <ol className="m-0 mt-3 flex list-none flex-col p-0">
        {requirements.map((req, index) => {
          const source = sourceText(req)
          return (
            <li key={req.id} className="flex gap-3 border-b border-border-subtle py-2.5 last:border-b-0">
              <span className="w-4 flex-none text-[13px] text-muted-foreground">{index + 1}</span>
              <div className="min-w-0 flex-1">
                <div className="break-words">{req.text}</div>
                {source && <div className="mt-0.5 text-xs text-muted-foreground">Источник: {source}</div>}
              </div>
            </li>
          )
        })}
      </ol>
    </SectionCard>
  )
}
