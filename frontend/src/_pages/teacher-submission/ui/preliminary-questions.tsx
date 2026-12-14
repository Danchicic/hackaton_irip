"use client"

import { useQuery } from "@tanstack/react-query"
import { CheckIcon } from "lucide-react"
import { cn } from "cn"

import type { ApiSchema } from "@/shared/api"
import { Eyebrow } from "@/shared/ui/page"
import { EmptyState, ListSkeleton, QueryState } from "@/shared/ui/states"

import { submissionQuestionsQuery } from "../api/queries"

type Question = ApiSchema<"Question">

const ANSWER_BOX = "m-0 mt-1.5 rounded-lg bg-muted px-3.5 py-2.5"

function OpenQuestion({ question }: { question: Question }) {
  return (
    <div>
      <div className="font-semibold">{question.text}</div>
      {question.reference_answer ? (
        <p className={ANSWER_BOX}>
          <span className="sr-only">Эталонный ответ: </span>
          {question.reference_answer}
        </p>
      ) : (
        <p className={cn(ANSWER_BOX, "text-muted-foreground")}>Эталонный ответ не задан</p>
      )}
    </div>
  )
}

function ClosedQuestion({ question }: { question: Question }) {
  return (
    <div>
      <div className="font-semibold">{question.text}</div>
      <ol className={cn(ANSWER_BOX, "flex list-none flex-col gap-1")}>
        {(question.options ?? []).map((option, index) => {
          const correct = index === question.correct_option
          return (
            <li key={index} className={cn("flex items-start gap-2", correct ? "font-medium" : "text-muted-foreground")}>
              {correct ? (
                <CheckIcon role="img" aria-label="Верный ответ" strokeWidth={2.4} className="mt-0.5 size-4 flex-none text-success" />
              ) : (
                <span aria-hidden="true" className="w-4 flex-none" />
              )}
              {option}
            </li>
          )
        })}
      </ol>
    </div>
  )
}

function Group({ title, items }: { title?: string; items: Question[] }) {
  if (items.length === 0) return null
  return (
    <div className="flex flex-col gap-4">
      {title && <Eyebrow>{title} · {items.length}</Eyebrow>}
      {items.map((q) => (q.kind === "open" ? <OpenQuestion key={q.id} question={q} /> : <ClosedQuestion key={q.id} question={q} />))}
    </div>
  )
}

/**
 * «Предварительные вопросы и ответы»: открытые и закрытые вопросы задания с эталонными ответами.
 * Ответы студента не собираются — он отвечает устно на защите (`docs/design/README.md`).
 */
export function PreliminaryQuestions({ submissionId }: { submissionId: string }) {
  const query = useQuery(submissionQuestionsQuery(submissionId))
  return (
    <QueryState
      query={query}
      loading={<ListSkeleton rows={2} className="mt-4" />}
      errorTitle="Не удалось загрузить вопросы"
      isEmpty={(data) => data.items.length === 0}
      empty={<EmptyState className="mt-4 border-0 py-6" title="Вопросов нет" description="В задании нет предварительных вопросов." />}
    >
      {(data) => {
        const sorted = [...data.items].sort((a, b) => a.position - b.position)
        const open = sorted.filter((q) => q.kind === "open")
        const closed = sorted.filter((q) => q.kind === "closed")
        const grouped = open.length > 0 && closed.length > 0
        return (
          <div className="mt-4 flex flex-col gap-6">
            <Group title={grouped ? "Открытые" : undefined} items={open} />
            <Group title={grouped ? "Закрытые" : undefined} items={closed} />
          </div>
        )
      }}
    </QueryState>
  )
}
