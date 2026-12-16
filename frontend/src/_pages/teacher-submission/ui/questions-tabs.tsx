"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { EyeIcon, EyeOffIcon, PencilIcon, WandSparklesIcon } from "lucide-react"
import { toast } from "sonner"

import { EvidenceList, toEvidenceList } from "@/entities/evidence"
import { getErrorMessage, type ApiSchema } from "@/shared/api"
import { Badge } from "@/shared/ui/badge"
import { Button } from "@/shared/ui/button"
import { Textarea } from "@/shared/ui/textarea"
import { Spinner } from "@/shared/ui/spinner"
import { ErrorState, ListSkeleton } from "@/shared/ui/states"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/tabs"

import {
  useFeedbackVisibility,
  useGenerateIndividualQuestions,
  useIndividualQuestionsVisibility,
  useUpdateIndividualQuestion,
} from "../api/mutations"
import { feedbackQuery, individualQuestionsQuery } from "../api/queries"
import { PreliminaryQuestions } from "./preliminary-questions"
import type { TeacherSubmission } from "../model/metrics"
import { PublishableList } from "./publishable-list"
import { useOpenSource } from "./source-viewer"

function EmptyNote({ children }: { children: React.ReactNode }) {
  return <p className="m-0 text-[13px] text-muted-foreground">{children}</p>
}

type IndividualQuestion = ApiSchema<"IndividualQuestion">

/** Правка текста одного вопроса: сохраняется только он, видимость остальных не меняется. */
function QuestionEditor({
  submissionId,
  question,
  onDone,
}: {
  submissionId: string
  question: IndividualQuestion
  onDone: () => void
}) {
  const update = useUpdateIndividualQuestion(submissionId)
  const [text, setText] = useState(question.text)
  const save = () =>
    update.mutate(
      { questionId: question.id, body: { text } },
      {
        onSuccess: () => {
          toast.success("Вопрос сохранён")
          onDone()
        },
        onError: (error) => toast.error(getErrorMessage(error)),
      },
    )
  return (
    <div className="mt-2 flex flex-col gap-2">
      <Textarea
        aria-label="Текст вопроса"
        value={text}
        onChange={(event) => setText(event.target.value)}
        rows={3}
      />
      <div className="flex gap-2">
        <Button type="button" size="sm" onClick={save} disabled={update.isPending || !text.trim()}>
          Сохранить
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={onDone} disabled={update.isPending}>
          Отмена
        </Button>
      </div>
    </div>
  )
}

function QuestionActions({
  submissionId,
  question,
  position,
  onEdit,
}: {
  submissionId: string
  question: IndividualQuestion
  position: number
  onEdit: () => void
}) {
  const update = useUpdateIndividualQuestion(submissionId)
  const visible = question.visible_to_student
  const toggle = () =>
    update.mutate(
      { questionId: question.id, body: { visible_to_student: !visible } },
      {
        onSuccess: () => toast.success(visible ? `Вопрос ${position} скрыт от студента` : `Вопрос ${position} опубликован`),
        onError: (error) => toast.error(getErrorMessage(error)),
      },
    )
  return (
    <>
      {visible && <Badge variant="success">Студент видит</Badge>}
      <Button type="button" variant="ghost" size="icon-sm" aria-label={`Изменить вопрос ${position}`} onClick={onEdit}>
        <PencilIcon aria-hidden="true" />
      </Button>
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-pressed={visible}
        aria-label={visible ? `Скрыть вопрос ${position} от студента` : `Опубликовать вопрос ${position} студенту`}
        title={visible ? "Скрыть от студента" : "Опубликовать только этот вопрос"}
        disabled={update.isPending}
        onClick={toggle}
      >
        {visible ? <EyeOffIcon aria-hidden="true" /> : <EyeIcon aria-hidden="true" />}
      </Button>
    </>
  )
}

function IndividualQuestionsTab({ submissionId }: { submissionId: string }) {
  const [editing, setEditing] = useState<string | null>(null)
  const query = useQuery(individualQuestionsQuery(submissionId))
  const visibility = useIndividualQuestionsVisibility(submissionId)
  const generate = useGenerateIndividualQuestions(submissionId)

  if (query.isPending) return <ListSkeleton rows={3} className="mt-4" />
  if (query.isError) return <ErrorState className="mt-4" error={query.error} onRetry={() => void query.refetch()} />

  const generating = query.data.generating || generate.isPending
  return (
    <PublishableList
      noun="вопросы"
      items={query.data.items.map((q, index) => ({
        id: q.id,
        text: q.text,
        visible: q.visible_to_student,
        notes: [
          ...(q.edited_at ? ["Изменён преподавателем"] : []),
          ...(q.basis ? [`Основание: ${q.basis}`] : []),
          ...(q.reference_answer ? [`Ожидаемый ответ: ${q.reference_answer}`] : []),
        ],
        extra:
          editing === q.id ? (
            <QuestionEditor submissionId={submissionId} question={q} onDone={() => setEditing(null)} />
          ) : undefined,
        actions: (
          <QuestionActions submissionId={submissionId} question={q} position={index + 1} onEdit={() => setEditing(q.id)} />
        ),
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

function FeedbackTab({ submission }: { submission: TeacherSubmission }) {
  const submissionId = submission.id
  const openSource = useOpenSource()
  const query = useQuery(feedbackQuery(submissionId))
  const requirements = new Map(submission.requirements.map((r) => [r.requirement_id, r]))
  const visibility = useFeedbackVisibility(submissionId)

  if (query.isPending) return <ListSkeleton rows={3} className="mt-4" />
  if (query.isError) return <ErrorState className="mt-4" error={query.error} onRetry={() => void query.refetch()} />

  return (
    <PublishableList
      noun="замечания"
      items={query.data.items.map((item) => {
        const requirement = item.requirement_id ? requirements.get(item.requirement_id) : undefined
        // Замечание → требование → файл и строки: подтверждения того же требования в проверенной версии.
        const files = toEvidenceList(requirement?.evidence).filter((e) => e.kind === "file")
        return {
          id: item.id,
          text: item.text,
          visible: item.visible_to_student,
          notes: item.requirement_text
            ? [`${requirement ? `Требование ${requirement.position}` : "Требование"}: ${item.requirement_text}`]
            : [],
          extra:
            files.length > 0 ? (
              <EvidenceList className="mt-2" title="Где в коде" items={files} onOpenFile={openSource} />
            ) : undefined,
        }
      })}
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
export function QuestionsTabs({ submission }: { submission: TeacherSubmission }) {
  const submissionId = submission.id
  const [tab, setTab] = useState("preliminary")
  return (
    <section aria-label="Вопросы и замечания" className="rounded-xl border border-border bg-card px-6 pt-2 pb-6">
      {/* forceMount: правка вопроса не теряется, пока преподаватель смотрит соседнюю вкладку (замечание, код) */}
      <Tabs value={tab} onValueChange={setTab} className="gap-0">
        <TabsList aria-label="Вопросы" className="flex-wrap gap-x-3">
          <TabsTrigger value="preliminary">Предварительные вопросы и ответы</TabsTrigger>
          <TabsTrigger value="individual">Вопросы по работе студента</TabsTrigger>
          <TabsTrigger value="feedback">Замечания студенту</TabsTrigger>
        </TabsList>
        <TabsContent value="preliminary" forceMount hidden={tab !== "preliminary"}>
          <PreliminaryQuestions submissionId={submissionId} />
        </TabsContent>
        <TabsContent value="individual" forceMount hidden={tab !== "individual"}>
          <IndividualQuestionsTab submissionId={submissionId} />
        </TabsContent>
        <TabsContent value="feedback" forceMount hidden={tab !== "feedback"}>
          <FeedbackTab submission={submission} />
        </TabsContent>
      </Tabs>
    </section>
  )
}
