"use client"

import { createContext, use, useState } from "react"
import { useQuery } from "@tanstack/react-query"

import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/shared/ui/sheet"
import { ErrorState, ListSkeleton } from "@/shared/ui/states"

import { CodeLines, linesLabel, parseSourceRef, sourceFileQuery, versionLabel, type SourceRef } from "@/entities/source-code"

type OpenSource = (ref: string) => void

const SourceViewerContext = createContext<OpenSource | null>(null)

/** Открыть файл подтверждения (`app/server.py:40-52`) в коде проверенной версии. Вне провайдера — `undefined`. */
export function useOpenSource(): OpenSource | undefined {
  return use(SourceViewerContext) ?? undefined
}

function SourceBody({ submissionId, target }: { submissionId: string; target: SourceRef }) {
  const query = useQuery(sourceFileQuery(submissionId, target.path))

  if (query.isPending) return <ListSkeleton rows={8} className="p-4" />
  if (query.isError) return <ErrorState className="m-4" error={query.error} onRetry={() => void query.refetch()} />

  const file = query.data
  if (file.binary) return <p className="m-4 text-muted-foreground">Бинарный файл: показать текст нельзя.</p>
  return (
    <>
      <CodeLines className="min-h-0 flex-1" content={file.content} start={target.start} end={target.end} />
      {file.truncated && <p className="m-0 bg-code px-4 py-2 text-xs text-code-foreground/70">Файл обрезан до 512 КБ.</p>}
    </>
  )
}

function SourceHeader({ submissionId, target }: { submissionId: string; target: SourceRef }) {
  const query = useQuery(sourceFileQuery(submissionId, target.path))
  const source = query.data?.source
  const lines = linesLabel(target.start, target.end)
  return (
    <SheetHeader>
      <SheetTitle className="font-mono text-sm break-all">{target.path}</SheetTitle>
      <SheetDescription>
        {[
          lines,
          source && `попытка ${source.attempt_number}`,
          source && versionLabel(source.version),
        ]
          .filter(Boolean)
          .join(" · ")}
      </SheetDescription>
    </SheetHeader>
  )
}

/**
 * Код проверенной версии работы: файл из снимка попытки (коммит или нормализованный ZIP),
 * строки из подтверждения подсвечены. Открывается из подтверждений требований, сценариев и замечаний.
 */
export function SourceViewerProvider({ submissionId, children }: { submissionId: string; children: React.ReactNode }) {
  const [target, setTarget] = useState<SourceRef | null>(null)
  const open: OpenSource = (ref) => {
    const parsed = parseSourceRef(ref)
    if (parsed) setTarget(parsed)
  }
  return (
    <SourceViewerContext value={open}>
      {children}
      <Sheet open={target !== null} onOpenChange={(value) => !value && setTarget(null)}>
        <SheetContent side="right" className="flex w-full flex-col gap-0 p-0 sm:max-w-3xl">
          {target && (
            <>
              <SourceHeader submissionId={submissionId} target={target} />
              <SourceBody key={`${target.path}:${target.start}`} submissionId={submissionId} target={target} />
            </>
          )}
        </SheetContent>
      </Sheet>
    </SourceViewerContext>
  )
}
