"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { GitCompareArrowsIcon, PlayIcon } from "lucide-react"
import { toast } from "sonner"

import { CodeLines, linesLabel, sourceFileQuery } from "@/entities/source-code"
import { getErrorMessage, type ApiSchema } from "@/shared/api"
import { Badge } from "@/shared/ui/badge"
import { Button } from "@/shared/ui/button"
import { SectionCard } from "@/shared/ui/section-card"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/shared/ui/sheet"
import { ErrorState, ListSkeleton } from "@/shared/ui/states"
import { Spinner } from "@/shared/ui/spinner"

import { useRunSimilarity } from "../api/mutations"
import { similarityQuery } from "../api/queries"

type Pair = ApiSchema<"SimilarityPair">
type Place = ApiSchema<"SimilarityPlace">

const LEVEL: Record<Pair["level"], { label: string; variant: "success" | "warning" | "danger" }> = {
  low: { label: "Низкое", variant: "success" },
  moderate: { label: "Среднее", variant: "warning" },
  high: { label: "Высокое", variant: "danger" },
}

function FragmentSide({ submissionId, who, place }: { submissionId: string; who: string; place: Place }) {
  const query = useQuery(sourceFileQuery(submissionId, place.path))
  return (
    <figure className="m-0 min-w-0 flex-[1_1_320px]">
      <figcaption className="mb-1 text-xs text-muted-foreground">
        {who} · <span className="font-mono">{place.path}</span> · {linesLabel(place.start, place.end)}
      </figcaption>
      {query.isPending ? (
        <ListSkeleton rows={4} />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <CodeLines className="rounded-md" content={query.data.content} start={place.start} end={place.end} context={2} />
      )}
    </figure>
  )
}

/** Совпавшие фрагменты пары рядом: файл и строки в обеих сданных версиях. */
function PairSheet({ pair, onClose }: { pair: Pair | null; onClose: () => void }) {
  return (
    <Sheet open={pair !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent side="right" className="flex w-full flex-col gap-0 overflow-y-auto sm:max-w-5xl">
        {pair && (
          <>
            <SheetHeader>
              <SheetTitle>
                {pair.a.student.full_name} ↔ {pair.b.student.full_name}
              </SheetTitle>
              <SheetDescription>
                Совпало {pair.percent} % собственного кода (шаблон исключён). Это повод обсудить решение на защите, а не
                вывод о списывании.
              </SheetDescription>
            </SheetHeader>
            <ol className="m-0 flex list-none flex-col gap-5 px-4 pb-6">
              {pair.fragments.map((fragment, index) => (
                <li key={index} className="flex flex-col gap-2">
                  <div className="text-[13px] font-medium">Фрагмент {index + 1}</div>
                  <div className="flex flex-wrap gap-3">
                    <FragmentSide submissionId={pair.a.submission_id} who={pair.a.student.full_name} place={fragment.a} />
                    <FragmentSide submissionId={pair.b.submission_id} who={pair.b.student.full_name} place={fragment.b} />
                  </div>
                </li>
              ))}
            </ol>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}

/**
 * Сходство работ: пары сдач с общим кодом вне шаблона преподавателя. Переименование переменных
 * не скрывает копию. Решение принимает преподаватель — автоматических обвинений нет.
 */
export function SimilarityPanel({ assignmentId }: { assignmentId: string }) {
  const query = useQuery(similarityQuery(assignmentId))
  const run = useRunSimilarity(assignmentId)
  const [open, setOpen] = useState<Pair | null>(null)

  const action = (
    <Button
      type="button"
      variant="outline"
      size="sm"
      disabled={run.isPending}
      onClick={() =>
        run.mutate(undefined, {
          onSuccess: (data) => toast.success(`Сравнение выполнено: сдач — ${data.compared}`),
          onError: (error) => toast.error(getErrorMessage(error)),
        })
      }
    >
      {run.isPending ? <Spinner aria-hidden="true" /> : <PlayIcon data-icon="inline-start" aria-hidden="true" />}
      {run.isPending ? "Сравниваем…" : "Запустить сравнение"}
    </Button>
  )

  return (
    <SectionCard title="Сходство работ" aside={action}>
      {query.isPending ? (
        <ListSkeleton rows={2} className="mt-3" />
      ) : query.isError ? (
        <ErrorState className="mt-3" error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <>
          <p className="m-0 mt-1 text-[13px] text-muted-foreground">
            {query.data.template_excluded
              ? "Код из шаблона преподавателя исключён из сравнения."
              : "Шаблон не задан: общий стартовый код может давать совпадения."}{" "}
            Совпадение — повод обсудить решение на защите, а не вывод о списывании.
          </p>
          {query.data.pairs.length === 0 ? (
            <p className="m-0 mt-3 text-[13px] text-muted-foreground">
              {query.data.compared > 0 ? "Похожих пар нет." : "Сравнение ещё не выполнялось."}
            </p>
          ) : (
            <ul className="m-0 mt-2 flex list-none flex-col p-0">
              {query.data.pairs.map((pair) => (
                <li
                  key={`${pair.a.attempt_id}-${pair.b.attempt_id}`}
                  className="flex flex-wrap items-center gap-3 border-b border-border-subtle py-2.5 last:border-b-0"
                >
                  <span className="min-w-0 flex-[1_1_280px]">
                    {pair.a.student.full_name} ↔ {pair.b.student.full_name}
                  </span>
                  <Badge variant={LEVEL[pair.level].variant}>
                    {pair.percent} % · {LEVEL[pair.level].label}
                  </Badge>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    disabled={pair.fragments.length === 0}
                    aria-label={`Сравнить фрагменты: ${pair.a.student.full_name} и ${pair.b.student.full_name}`}
                    onClick={() => setOpen(pair)}
                  >
                    <GitCompareArrowsIcon data-icon="inline-start" aria-hidden="true" />
                    Фрагменты: {pair.fragments.length}
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <PairSheet pair={open} onClose={() => setOpen(null)} />
    </SectionCard>
  )
}
