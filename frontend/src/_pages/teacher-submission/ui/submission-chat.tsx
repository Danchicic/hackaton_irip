"use client"

import { useMemo } from "react"
import { useRouter } from "next/navigation"
import { useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"

import { AgentChat, submissionChatAdapter } from "@/features/agent-chat"
import { queryKeys } from "@/shared/api"
import { routes } from "@/shared/config"
import { formatCount, WORDS } from "@/shared/lib/plural"

import type { TeacherSubmission } from "../model/metrics"
import { useOpenSource } from "./source-viewer"

const GITHUB_SUGGESTIONS = ["Запусти тесты и покажи покрытие по модулям", "Проверь, что проект запускается одной командой"]
const DOCUMENT_SUGGESTIONS = ["Где в работе описана архитектура?", "Есть ли в работе выводы по результатам?"]

/**
 * Чат с AssistantAgent по текущей попытке. GitHub — агент работает с ВМ (строка статуса ВМ),
 * документ — отвечает по файлу, управления ВМ нет (`docs/frontend/prd.md` 4.2).
 */
export function SubmissionChat({ submission }: { submission: TeacherSubmission }) {
  const adapter = useMemo(() => submissionChatAdapter(submission.id), [submission.id])
  const queryClient = useQueryClient()
  const router = useRouter()
  const openSource = useOpenSource()
  const { attempt } = submission
  const isDocument = attempt.kind === "file"
  const file = attempt.file

  const documentLine = file
    ? `Агент отвечает по документу ${file.original_name}${file.page_count ? ` · ${formatCount(file.page_count, WORDS.page)}` : ""}`
    : "Агент отвечает по документу"

  return (
    // key: новая попытка — новый диалог, контекст разных сдач не смешивается
    <AgentChat
      key={attempt.id}
      adapter={adapter}
      title="Чат с агентом"
      sandboxStatus={isDocument ? undefined : submission.sandbox_status}
      subtitle={isDocument ? documentLine : undefined}
      placeholder={isDocument ? "Спросите по документу…" : "Попросите агента проверить код…"}
      suggestions={isDocument ? DOCUMENT_SUGGESTIONS : GITHUB_SUGGESTIONS}
      onOpenFile={isDocument ? undefined : openSource}
      onEvent={(event) => {
        if (event.event === "scenario.drafted") {
          void queryClient.invalidateQueries({
            queryKey: queryKeys.teacher.assignmentScenarios(submission.assignment.id),
          })
          toast.info("Проверка сохранена черновиком. Утвердите её на странице работы, чтобы применять к новым сдачам.", {
            action: {
              label: "Открыть",
              onClick: () => router.push(routes.teacher.assignment(submission.assignment.id)),
            },
          })
        }
      }}
    />
  )
}
