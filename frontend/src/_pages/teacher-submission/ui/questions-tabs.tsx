"use client"

import { useQuery } from "@tanstack/react-query"
import { WandSparklesIcon } from "lucide-react"
import { toast } from "sonner"

import { getErrorMessage } from "@/shared/api"
import { Button } from "@/shared/ui/button"
import { Spinner } from "@/shared/ui/spinner"
import { ErrorState, ListSkeleton } from "@/shared/ui/states"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/tabs"

import {
  useFeedbackVisibility,
  useGenerateIndividualQuestions,
  useIndividualQuestionsVisibility,
} from "../api/mutations"
import { feedbackQuery, individualQuestionsQuery } from "../api/queries"
import { PreliminaryQuestions } from "./preliminary-questions"
import { PublishableList } from "./publishable-list"

function EmptyNote({ children }: { children: React.ReactNode }) {
  return <p className="m-0 text-[13px] text-muted-foreground">{children}</p>
}

function IndividualQuestionsTab({ submissionId }: { submissionId: string }) {
  const query = useQuery(individualQuestionsQuery(submissionId))
  const visibility = useIndividualQuestionsVisibility(submissionId)
  const generate = useGenerateIndividualQuestions(submissionId)

  if (query.isPending) return <ListSkeleton rows={3} className="mt-4" />
  if (query.isError) return <ErrorState className="mt-4" error={query.error} onRetry={() => void query.refetch()} />

  const generating = query.data.generating || generate.isPending
  return (
    <PublishableList
      noun="вопросы"
      items={query.data.items.map((q) => ({
        id: q.id,
        text: q.text,
        visible: q.visible_to_student,
        notes: [
          ...(q.basis ? [`Основание: ${q.basis}`] : []),
          ...(q.reference_answer ? [`Ожидаемый ответ: ${q.reference_answer}`] : []),
        ],
      }))}
      hints={{
        hidden: "Составлены ИИ по этой работе. Сейчас их видите только вы.",
        shown: "Студент видит эти вопросы и может подготовиться к защите.",
        partial: (shown, total) => `Студент видит ${shown} из ${total}. Остальные видите только вы.`,
      }}
      pending={visibility.isPending}
      onToggle={(visible) =>
        visibility.mutate(visible, { onError: (error) => toast.error(getErrorMessage(error)) })
      }
      empty={
        <EmptyNote>
          {generating ? "ИИ составляет вопросы по работе…" : "Вопросов по работе пока нет. Их составляет ИИ после проверки."}
        </EmptyNote>
      }
      footer={
        <Button
          type="button"
          variant="dashed"
          className="mt-3"
          disabled={generating}
          onClick={() => generate.mutate(undefined, { onError: (error) => toast.error(getErrorMessage(error)) })}
        >
          {generating ? <Spinner aria-hidden="true" /> : <WandSparklesIcon data-icon="inline-start" aria-hidden="true" />}
          {generating ? "Генерируем вопросы…" : "Сгенерировать ещё"}
        </Button>
      }
    />
  )
}

function FeedbackTab({ submissionId }: { submissionId: string }) {
  const query = useQuery(feedbackQuery(submissionId))
  const visibility = useFeedbackVisibility(submissionId)

  if (query.isPending) return <ListSkeleton rows={3} className="mt-4" />
  if (query.isError) return <ErrorState className="mt-4" error={query.error} onRetry={() => void query.refetch()} />

  return (
    <PublishableList
      noun="замечания"
      items={query.data.items.map((item) => ({
        id: item.id,
        text: item.text,
        visible: item.visible_to_student,
        notes: item.requirement_text ? [`Требование: ${item.requirement_text}`] : [],
      }))}
      hints={{
        hidden: "Замечания ИИ по требованиям. Сейчас их видите только вы.",
        shown: "Студент видит эти замечания на странице работы.",
        partial: (shown, total) => `Студент видит ${shown} из ${total}. Остальные видите только вы.`,
      }}
      pending={visibility.isPending}
      onToggle={(visible) =>
        visibility.mutate(visible, { onError: (error) => toast.error(getErrorMessage(error)) })
      }
      empty={<EmptyNote>Замечаний нет: ИИ формирует их после проверки по непройденным требованиям.</EmptyNote>}
    />
  )
}

/**
 * Вкладки под требованиями: предварительные вопросы, вопросы по работе и замечания студенту
 * (третья вкладка добавлена по `docs/design/README.md`).
 */
export function QuestionsTabs({ submissionId }: { submissionId: string }) {
  return (
    <section aria-label="Вопросы и замечания" className="rounded-xl border border-border bg-card px-6 pt-2 pb-6">
      <Tabs defaultValue="preliminary" className="gap-0">
        <TabsList aria-label="Вопросы" className="flex-wrap gap-x-3">
          <TabsTrigger value="preliminary">Предварительные вопросы и ответы</TabsTrigger>
          <TabsTrigger value="individual">Вопросы по работе студента</TabsTrigger>
          <TabsTrigger value="feedback">Замечания студенту</TabsTrigger>
        </TabsList>
        <TabsContent value="preliminary">
          <PreliminaryQuestions submissionId={submissionId} />
        </TabsContent>
        <TabsContent value="individual">
          <IndividualQuestionsTab submissionId={submissionId} />
        </TabsContent>
        <TabsContent value="feedback">
          <FeedbackTab submissionId={submissionId} />
        </TabsContent>
      </Tabs>
    </section>
  )
}
