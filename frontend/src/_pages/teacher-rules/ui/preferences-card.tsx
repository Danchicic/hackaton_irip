"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { PencilIcon, Trash2Icon } from "lucide-react"
import { toast } from "sonner"

import { getErrorMessage, type ApiSchema } from "@/shared/api"
import { formatCount, WORDS } from "@/shared/lib/plural"
import { Badge } from "@/shared/ui/badge"
import { Button } from "@/shared/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/shared/ui/dialog"
import { SectionCard } from "@/shared/ui/section-card"
import { EmptyState, ErrorState, ListSkeleton } from "@/shared/ui/states"
import { Textarea } from "@/shared/ui/textarea"

import { preferencesQuery, usePreferenceMutations } from "../api/profile"

type Preference = ApiSchema<"Preference">

const STATE: Record<Preference["state"], { label: string; variant: "success" | "info" | "neutral" }> = {
  active: { label: "Учитывается", variant: "success" },
  observed: { label: "Замечено один раз", variant: "info" },
  suspended: { label: "Приостановлено", variant: "neutral" },
}

function scopeText(p: Preference): string {
  return p.scope === "general" ? "Во всех ваших дисциплинах" : `Только в дисциплине «${p.discipline_name ?? "—"}»`
}

/** «Профиль работы»: на каких заданиях основан вывод (только названия, без переписки). */
function basisText(p: Preference): string {
  const titles = [...new Set(p.basis.map((b) => b.assignment_title).filter(Boolean))]
  const count = new Set(p.basis.map((b) => b.assignment_id)).size
  const head = `Основание: ${formatCount(count, WORDS.assignment)}`
  return titles.length ? `${head} — ${titles.map((t) => `«${t}»`).join(", ")}` : head
}

function PreferenceForm({
  preference,
  pending,
  onSubmit,
  onCancel,
}: {
  preference: Preference
  pending: boolean
  onSubmit: (body: { statement: string; action: string }) => void
  onCancel: () => void
}) {
  const [statement, setStatement] = useState(preference.statement)
  const [action, setAction] = useState(preference.action)
  const valid = statement.trim() && action.trim()
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(event) => {
        event.preventDefault()
        if (valid) onSubmit({ statement: statement.trim(), action: action.trim() })
      }}
    >
      <label className="flex flex-col gap-1 text-[13px] text-muted-foreground">
        Что ИИ заметил
        <Textarea value={statement} maxLength={500} rows={2} onChange={(e) => setStatement(e.target.value)} />
      </label>
      <label className="flex flex-col gap-1 text-[13px] text-muted-foreground">
        Как это меняет новый черновик
        <Textarea value={action} maxLength={1000} rows={2} onChange={(e) => setAction(e.target.value)} />
      </label>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={pending || !valid}>
          Сохранить
        </Button>
        <Button type="button" size="sm" variant="outline" onClick={onCancel} disabled={pending}>
          Отмена
        </Button>
      </div>
    </form>
  )
}

/**
 * Предпочтения, выведенные из чатов заданий. Учитывается только то, что повторилось в двух разных
 * заданиях. Исправление или удаление здесь меняет будущие черновики, опубликованные задания не трогает.
 */
export function PreferencesCard() {
  const query = useQuery(preferencesQuery())
  const m = usePreferenceMutations()
  const [editing, setEditing] = useState<string | null>(null)
  const [removing, setRemoving] = useState<Preference | null>(null)
  const fail = (error: unknown) => toast.error(getErrorMessage(error))

  return (
    <SectionCard title="Что ИИ заметил в ваших заданиях">
      <p className="m-0 mt-1 text-[13px] text-muted-foreground">
        При включённом «Личностном профиле» ИИ замечает повторяющиеся уточнения в чатах заданий. Подход начинает
        учитываться, когда вы применили его в двух разных заданиях. Рядом с таким пунктом черновика будет пометка
        «Ваш подход».
      </p>
      {query.isPending ? (
        <ListSkeleton rows={2} className="mt-4" />
      ) : query.isError ? (
        <ErrorState className="mt-4" error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState
          className="mt-4"
          title="Пока ничего не замечено"
          description="Обсуждайте черновики в чате как обычно: выводы появятся после публикации заданий."
        />
      ) : (
        <ul className="m-0 mt-3 flex list-none flex-col p-0">
          {query.data.items.map((p) => (
            <li key={p.id} className="flex gap-3 border-b border-border-subtle py-3 last:border-b-0">
              <div className="min-w-0 flex-1">
                {editing === p.id ? (
                  <PreferenceForm
                    preference={p}
                    pending={m.update.isPending}
                    onCancel={() => setEditing(null)}
                    onSubmit={(body) =>
                      m.update.mutate(
                        { id: p.id, body },
                        { onSuccess: () => setEditing(null), onError: fail },
                      )
                    }
                  />
                ) : (
                  <>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={STATE[p.state].variant}>{STATE[p.state].label}</Badge>
                      <span className="text-xs text-muted-foreground">{scopeText(p)}</span>
                      {p.edited_by_teacher && <span className="text-xs text-muted-foreground">· исправлено вами</span>}
                    </div>
                    <div className="mt-1.5 break-words font-medium">{p.statement}</div>
                    <div className="mt-1 text-[13px] break-words text-muted-foreground">
                      {p.applies_when ? `Когда: ${p.applies_when.replace(/[.\s]+$/, "")}. ` : ""}В черновике: {p.action}
                    </div>
                    <div className="mt-1 text-xs text-muted-foreground">{basisText(p)}</div>
                    {p.state_reason && <div className="mt-1 text-xs text-muted-foreground">{p.state_reason}</div>}
                  </>
                )}
              </div>
              {editing !== p.id && (
                <div className="flex flex-none gap-1">
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    aria-label={`Исправить вывод «${p.statement}»`}
                    onClick={() => setEditing(p.id)}
                  >
                    <PencilIcon aria-hidden="true" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon-sm"
                    aria-label={`Удалить вывод «${p.statement}»`}
                    onClick={() => setRemoving(p)}
                  >
                    <Trash2Icon aria-hidden="true" />
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      <Dialog open={removing !== null} onOpenChange={(open) => !open && setRemoving(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Удалить вывод из профиля?</DialogTitle>
            <DialogDescription>
              ИИ перестанет предлагать этот подход в новых черновиках и не восстановит его по прошлым заданиям.
              Пункты уже опубликованных заданий не изменятся. Чтобы убрать пункт только из одного черновика,
              удалите его в самом черновике.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="outline">
                Отмена
              </Button>
            </DialogClose>
            <Button
              type="button"
              variant="destructive"
              disabled={m.remove.isPending}
              onClick={() =>
                removing &&
                m.remove.mutate(removing.id, {
                  onSuccess: () => {
                    setRemoving(null)
                    toast.success("Вывод удалён из профиля")
                  },
                  onError: fail,
                })
              }
            >
              Удалить из профиля
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </SectionCard>
  )
}
