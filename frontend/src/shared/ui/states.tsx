"use client"

import { RotateCwIcon } from "lucide-react"
import { cn } from "cn"

import { getErrorMessage } from "@/shared/api"
import { Button } from "@/shared/ui/button"
import { Skeleton } from "@/shared/ui/skeleton"
import { Spinner } from "@/shared/ui/spinner"

/**
 * Пустой результат — как «Ничего не найдено» на экране 1:
 * белая карточка, заголовок 16px/600, пояснение серым.
 */
function EmptyState({
  title,
  description,
  action,
  className,
}: {
  title: React.ReactNode
  description?: React.ReactNode
  action?: React.ReactNode
  className?: string
}) {
  return (
    <div
      role="status"
      className={cn("rounded-xl border border-border bg-card px-6 py-10 text-center", className)}
    >
      <div className="text-base font-semibold">{title}</div>
      {description && <div className="mt-1 text-muted-foreground">{description}</div>}
      {action && <div className="mt-4 flex justify-center">{action}</div>}
    </div>
  )
}

/**
 * Ошибка загрузки. Текст — из Problem Details (`getErrorMessage`),
 * кнопка «Повторить» вызывает `onRetry` (обычно `query.refetch`).
 */
function ErrorState({
  error,
  title = "Не удалось загрузить данные",
  onRetry,
  className,
}: {
  error?: unknown
  title?: React.ReactNode
  onRetry?: () => void
  className?: string
}) {
  return (
    <div
      role="alert"
      className={cn("rounded-xl border border-border bg-card px-6 py-10 text-center", className)}
    >
      <div className="text-base font-semibold">{title}</div>
      {error !== undefined && <div className="mt-1 text-muted-foreground">{getErrorMessage(error)}</div>}
      {onRetry && (
        <div className="mt-4 flex justify-center">
          <Button variant="outline" onClick={onRetry}>
            <RotateCwIcon data-icon="inline-start" aria-hidden="true" />
            Повторить
          </Button>
        </div>
      )}
    </div>
  )
}

/** Индикатор загрузки по центру области (или всего экрана — `fullscreen`). */
function LoadingState({
  label = "Загрузка…",
  fullscreen = false,
  className,
}: {
  label?: string
  fullscreen?: boolean
  className?: string
}) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "flex items-center justify-center gap-2 py-10 text-muted-foreground",
        fullscreen && "min-h-dvh",
        className
      )}
    >
      <Spinner aria-hidden="true" className="size-5" />
      <span>{label}</span>
    </div>
  )
}

/** Скелет таблицы/списка: `rows` полос высотой строки таблицы макета. */
function ListSkeleton({ rows = 4, className }: { rows?: number; className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn("flex flex-col gap-px overflow-hidden rounded-xl border border-border bg-card", className)}
    >
      <Skeleton className="h-11 rounded-none bg-card" />
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-6 border-t border-border-subtle px-6 py-4">
          <Skeleton className="h-4 w-1/3" />
          <Skeleton className="h-4 w-1/6" />
          <Skeleton className="h-4 w-1/6" />
          <Skeleton className="ml-auto h-5 w-20 rounded-full" />
        </div>
      ))}
    </div>
  )
}

type QueryLike<T> = {
  data: T | undefined
  error: unknown
  isPending: boolean
  isError: boolean
  refetch: () => unknown
}

/**
 * Единые состояния серверного запроса: загрузка → ошибка → пусто → данные.
 *
 * ```tsx
 * <QueryState query={assignmentsQuery} isEmpty={(d) => d.items.length === 0}
 *   empty={<EmptyState title="Работ пока нет" />}>
 *   {(data) => <AssignmentsTable rows={data.items} />}
 * </QueryState>
 * ```
 */
function QueryState<T>({
  query,
  children,
  loading = <LoadingState />,
  empty,
  isEmpty,
  errorTitle,
}: {
  query: QueryLike<T>
  children: (data: T) => React.ReactNode
  loading?: React.ReactNode
  empty?: React.ReactNode
  isEmpty?: (data: T) => boolean
  errorTitle?: React.ReactNode
}) {
  if (query.isPending) return <>{loading}</>
  if (query.isError || query.data === undefined) {
    return <ErrorState error={query.error} title={errorTitle} onRetry={() => void query.refetch()} />
  }
  if (empty && isEmpty?.(query.data)) return <>{empty}</>
  return <>{children(query.data)}</>
}

export { EmptyState, ErrorState, LoadingState, ListSkeleton, QueryState }
