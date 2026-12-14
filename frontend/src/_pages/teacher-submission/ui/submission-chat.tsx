"use client"

import { useMemo } from "react"
import { toast } from "sonner"

import { AgentChat, submissionChatAdapter } from "@/features/agent-chat"
import { formatCount, WORDS } from "@/shared/lib/plural"

import type { TeacherSubmission } from "../model/metrics"

const GITHUB_SUGGESTIONS = ["Запусти тесты и покажи покрытие по модулям", "Проверь, что проект запускается одной командой"]
const DOCUMENT_SUGGESTIONS = ["Где в работе описана архитектура?", "Есть ли в работе выводы по результатам?"]

/**
 * Чат с AssistantAgent по текущей попытке. GitHub — агент работает с ВМ (строка статуса ВМ),
 * документ — отвечает по файлу, управления ВМ нет (`docs/frontend/prd.md` 4.2).
 */
export function SubmissionChat({ submission }: { submission: TeacherSubmission }) {
  const adapter = useMemo(() => submissionChatAdapter(submission.id), [submission.id])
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
      onEvent={(event) => {
        if (event.event === "scenario.drafted") {
          toast.info("Агент подготовил черновик сценария проверки. Утвердить его можно в настройках проверок задания.")
        }
      }}
    />
  )
}
