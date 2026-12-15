"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { PencilIcon, PlusIcon, Trash2Icon } from "lucide-react"
import { toast } from "sonner"

import { getErrorMessage, type ApiSchema } from "@/shared/api"
import { routes } from "@/shared/config"
import { BackButton } from "@/shared/ui/back-button"
import { Button } from "@/shared/ui/button"
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select"
import { PageContainer, PageHeader } from "@/shared/ui/page"
import { SectionCard } from "@/shared/ui/section-card"
import { EmptyState, ErrorState, ListSkeleton, QueryState } from "@/shared/ui/states"
import { Textarea } from "@/shared/ui/textarea"

import { disciplineRulesQuery, teachingLoadQuery, useRuleMutations } from "../api/rules"
import { PreferencesCard } from "./preferences-card"

type Rule = ApiSchema<"MemoryRule">

const MAX_RULE = 2000

function RuleForm({
  initial = "",
  submitLabel,
  pending,
  onSubmit,
  onCancel,
}: {
  initial?: string
  submitLabel: string
  pending: boolean
  onSubmit: (text: string) => void
  onCancel?: () => void
}) {
  const [text, setText] = useState(initial)
  const value = text.trim()
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(event) => {
        event.preventDefault()
        if (value) onSubmit(value)
      }}
    >
      <Textarea
        aria-label="Текст правила"
        placeholder="Например: ответы API не должны содержать пароль пользователя или его хеш"
        value={text}
        maxLength={MAX_RULE}
        rows={2}
        onChange={(event) => setText(event.target.value)}
      />
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={pending || !value}>
          {submitLabel}
        </Button>
        {onCancel && (
          <Button type="button" size="sm" variant="outline" onClick={onCancel} disabled={pending}>
            Отмена
          </Button>
        )}
      </div>
    </form>
  )
}

function RulesList({ disciplineId }: { disciplineId: string }) {
  const query = useQuery(disciplineRulesQuery(disciplineId))
  const m = useRuleMutations(disciplineId)
  const [editing, setEditing] = useState<string | null>(null)
  const [adding, setAdding] = useState(false)
  const fail = (error: unknown) => toast.error(getErrorMessage(error))

  if (query.isPending) return <ListSkeleton rows={3} className="mt-4" />
  if (query.isError) return <ErrorState className="mt-4" error={query.error} onRetry={() => void query.refetch()} />
  const rules: Rule[] = query.data.items

  return (
    <>
      {rules.length === 0 ? (
        <EmptyState
          className="mt-4"
          title="Правил пока нет"
          description="Добавьте требования, которые действуют во всех работах этой дисциплины."
        />
      ) : (
        <ol className="m-0 mt-3 flex list-none flex-col p-0">
          {rules.map((rule, index) => (
            <li key={rule.id} className="flex gap-3 border-b border-border-subtle py-3 last:border-b-0">
              <span className="w-4 flex-none text-[13px] text-muted-foreground">{index + 1}</span>
              <div className="min-w-0 flex-1">
                {editing === rule.id ? (
                  <RuleForm
                    initial={rule.text}
                    submitLabel="Сохранить"
                    pending={m.update.isPending}
                    onCancel={() => setEditing(null)}
                    onSubmit={(text) =>
                      m.update.mutate(
                        { ruleId: rule.id, text },
                        { onSuccess: () => setEditing(null), onError: fail },
                      )
                    }
                  />
                ) : (
                  <div className="break-words">{rule.text}</div>
                )}
              </div>
              {editing !== rule.id && (
                <div className="flex flex-none gap-1">
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    aria-label={`Изменить правило ${index + 1}`}
                    onClick={() => setEditing(rule.id)}
                  >
                    <PencilIcon aria-hidden="true" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    aria-label={`Удалить правило ${index + 1}`}
                    disabled={m.remove.isPending}
                    onClick={() =>
                      m.remove.mutate(rule.id, {
                        onSuccess: () => toast.success(`Правило ${index + 1} удалено`),
                        onError: fail,
                      })
                    }
                  >
                    <Trash2Icon aria-hidden="true" />
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ol>
      )}
      <div className="mt-4">
        {adding ? (
          <RuleForm
            submitLabel="Добавить"
            pending={m.create.isPending}
            onCancel={() => setAdding(false)}
            onSubmit={(text) =>
              m.create.mutate(text, {
                onSuccess: () => {
                  setAdding(false)
                  toast.success("Правило добавлено")
                },
                onError: fail,
              })
            }
          />
        ) : (
          <Button type="button" variant="dashed" onClick={() => setAdding(true)}>
            <PlusIcon data-icon="inline-start" aria-hidden="true" />
            Добавить правило
          </Button>
        )}
      </div>
    </>
  )
}

/**
 * Правила дисциплины: требования преподавателя ко всем работам дисциплины. AssignmentAgent превращает
 * каждое в критерий задания с источником «Правило дисциплины»; другим дисциплинам и преподавателям они не видны.
 */
export function TeacherRulesPage() {
  const load = useQuery(teachingLoadQuery())
  const [selected, setSelected] = useState<string | null>(null)

  return (
    <PageContainer className="max-w-[880px]">
      <PageHeader
        breadcrumbs={[{ label: "Работы", href: routes.teacher.home() }, { label: "Правила дисциплин" }]}
        title="Правила дисциплин"
        description="Требования, которые ИИ учитывает при подготовке каждого задания дисциплины. Источник критерия показывается в задании."
      />
      <QueryState
        query={load}
        loading={<ListSkeleton rows={3} />}
        errorTitle="Не удалось загрузить дисциплины"
        isEmpty={(data) => data.disciplines.length === 0}
        empty={<EmptyState title="Нет дисциплин" description="Дисциплины появятся после назначения нагрузки." />}
      >
        {(data) => {
          const disciplineId = selected ?? data.disciplines[0].id
          return (
            <SectionCard title="Правила">
              <label className="mt-3 flex flex-col gap-1.5 text-[13px] text-muted-foreground">
                Дисциплина
                <NativeSelect value={disciplineId} onChange={(event) => setSelected(event.target.value)}>
                  {data.disciplines.map((d) => (
                    <NativeSelectOption key={d.id} value={d.id}>
                      {d.name}
                    </NativeSelectOption>
                  ))}
                </NativeSelect>
              </label>
              <RulesList key={disciplineId} disciplineId={disciplineId} />
            </SectionCard>
          )
        }}
      </QueryState>
      <PreferencesCard />
      <BackButton href={routes.teacher.home()} />
    </PageContainer>
  )
}
