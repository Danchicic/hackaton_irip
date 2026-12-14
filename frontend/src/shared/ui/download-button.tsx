"use client"

import { useMutation } from "@tanstack/react-query"
import { DownloadIcon } from "lucide-react"
import { toast } from "sonner"

import { downloadFile, getErrorMessage } from "@/shared/api"
import { Button } from "@/shared/ui/button"
import { Spinner } from "@/shared/ui/spinner"

type DownloadButtonProps = {
  fileId: string
  /** Имя сохраняемого файла (`original_name`). */
  fileName: string
  children?: React.ReactNode
  className?: string
}

/**
 * Кнопка «Скачать» (outline) для `GET /api/files/{id}/download`: экраны С3, С5, С5а, 7.
 * Пока файл загружается — спиннер и `disabled`, ошибка — тостом.
 */
function DownloadButton({ fileId, fileName, children = "Скачать", className }: DownloadButtonProps) {
  const download = useMutation({
    mutationFn: () => downloadFile(fileId, fileName),
    onError: (error) => toast.error(getErrorMessage(error, { not_found: "Файл не найден" })),
  })
  return (
    <Button
      type="button"
      variant="outline"
      className={className}
      disabled={download.isPending}
      aria-label={typeof children === "string" ? `${children} ${fileName}` : undefined}
      onClick={() => download.mutate()}
    >
      {download.isPending ? (
        <Spinner data-icon="inline-start" aria-hidden="true" />
      ) : (
        <DownloadIcon data-icon="inline-start" aria-hidden="true" />
      )}
      {children}
    </Button>
  )
}

export { DownloadButton, type DownloadButtonProps }
