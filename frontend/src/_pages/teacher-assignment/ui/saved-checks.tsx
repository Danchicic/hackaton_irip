"use client"

import { useQuery } from "@tanstack/react-query"
import { CheckIcon } from "lucide-react"
import { toast } from "sonner"

import { getErrorMessage } from "@/shared/api"
import { Badge } from "@/shared/ui/badge"
import { Button } from "@/shared/ui/button"
import { SectionCard } from "@/shared/ui/section-card"
import { ErrorState, ListSkeleton } from "@/shared/ui/states"

import { useApproveScenario } from "../api/mutations"
import { assignmentScenariosQuery } from "../api/queries"

/**
 * Сохранённые проверки: сценарии, которые преподаватель сохранил из чата по работе студента.
 * Черновик не применяется к сдачам, пока его не утвердили.
 */
export function SavedChecks({ assignmentId }: { assignmentId: string }) {
  const query = useQuery(assignmentScenariosQuery(assignmentId))
  const approve = useApproveScenario(assignmentId)

  if (query.isPending) return <ListSkeleton rows={2} />
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />
  const items = query.data.items
  if (items.length === 0) return null

  return (
    <SectionCard title="Сохранённые проверки" aside={`${items.length}`}>
      <p className="m-0 mt-1 text-[13px] text-muted-foreground">
        Сценарии из чата по работе. Утверждённые агент выполняет на новых сдачах и при перепроверке.
      </p>
      <ul className="m-0 mt-2 flex list-none flex-col p-0">
        {items.map((s) => (
          <li key={s.id} className="flex flex-wrap items-start gap-3 border-b border-border-subtle py-3 last:border-b-0">
            <div className="min-w-0 flex-[1_1_320px]">
              <div className="font-medium">{s.title}</div>
              {s.conditions && <div className="mt-0.5 text-xs text-muted-foreground">Условия: {s.conditions}</div>}
              {s.steps.length > 0 && (
                <ol className="m-0 mt-1 pl-5 text-[13px]">
                  {s.steps.map((step, index) => (
                    <li key={index}>{step}</li>
                  ))}
                </ol>
              )}
              <div className="mt-1 text-[13px]">Ожидается: {s.expected}</div>
            </div>
            {s.status === "approved" ? (
              <Badge variant="success">Утверждена</Badge>
            ) : (
              <div className="flex items-center gap-2">
                <Badge variant="warning">Черновик</Badge>
                <Button
                  type="button"
                  size="sm"
                  disabled={approve.isPending}
                  aria-label={`Утвердить проверку «${s.title}»`}
                  onClick={() =>
                    approve.mutate(s.id, {
                      onSuccess: () => toast.success("Проверка утверждена"),
                      onError: (error) => toast.error(getErrorMessage(error)),
                    })
                  }
                >
                  <CheckIcon data-icon="inline-start" aria-hidden="true" />
                  Утвердить
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </SectionCard>
  )
}
