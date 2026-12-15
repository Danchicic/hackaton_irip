"use client";

import { useId, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { UploadIcon } from "lucide-react";

import { getErrorMessage } from "@/shared/api";
import { formatCount, WORDS } from "@/shared/lib/plural";
import { Button } from "@/shared/ui/button";
import { FieldError } from "@/shared/ui/field";
import { FileTile } from "@/shared/ui/file-tile";
import { Spinner } from "@/shared/ui/spinner";

import { fileLimitsQuery, uploadMethodology, type FileInfo, type FileLimit } from "../api/draft-api";
import { DRAFT_ERROR_MESSAGES } from "../model/basics-schema";

const MB = 1024 * 1024;

function formatSize(bytes: number) {
  return bytes >= MB ? `${Math.round((bytes / MB) * 10) / 10} МБ` : `${Math.ceil(bytes / 1024)} КБ`;
}

/** Проверка файла по ограничениям `GET /api/files/limits` до отправки. */
export function checkFile(file: File, limit: FileLimit | undefined): string | null {
  if (!limit) return null;
  const ext = file.name.includes(".") ? `.${file.name.split(".").pop()?.toLowerCase()}` : "";
  const extensions = limit.extensions.map((e) => (e.startsWith(".") ? e : `.${e}`).toLowerCase());
  if (extensions.length && !extensions.includes(ext)) {
    return `Подходят файлы ${extensions.map((e) => e.slice(1).toUpperCase()).join(", ")}`;
  }
  if (file.size > limit.max_size_bytes) return `Файл больше ${formatSize(limit.max_size_bytes)}`;
  if (file.size === 0) return "Файл пустой";
  return null;
}

type MethodologyFieldProps = {
  value: FileInfo | null;
  onChange: (file: FileInfo | null) => void;
  /** Экран 2: «14 страниц · загружено» и подсказка; экран 6а — только имя. */
  variant?: "wizard" | "edit";
  invalidMessage?: string;
};

/**
 * Поле «Методичка»: загрузка через `POST /api/files` (`kind=methodology`),
 * плашка файла и кнопка «Заменить» (экраны 2 и 6а).
 */
export function MethodologyField({ value, onChange, variant = "wizard", invalidMessage }: MethodologyFieldProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const labelId = useId();
  const [localError, setLocalError] = useState<string | null>(null);
  const limits = useQuery(fileLimitsQuery());
  const limit = limits.data?.items.find((l) => l.kind === "methodology");

  const upload = useMutation({
    mutationFn: uploadMethodology,
    onSuccess: (file) => {
      setLocalError(null);
      onChange({
        id: file.id,
        original_name: file.original_name,
        content_type: file.content_type,
        size_bytes: file.size_bytes,
        page_count: file.page_count,
        sha256: "",
      });
    },
    onError: (error) => setLocalError(getErrorMessage(error, DRAFT_ERROR_MESSAGES)),
  });

  const pick = () => inputRef.current?.click();

  const onFile = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const problem = checkFile(file, limit);
    if (problem) {
      setLocalError(problem);
      return;
    }
    upload.mutate(file);
  };

  const accept = limit
    ? [...limit.extensions.map((e) => (e.startsWith(".") ? e : `.${e}`)), ...limit.content_types].join(",")
    : undefined;
  const error = localError ?? invalidMessage;

  const meta =
    variant === "wizard" && value
      ? [value.page_count !== null ? formatCount(value.page_count, WORDS.page) : null, "загружено"]
          .filter(Boolean)
          .join(" · ")
      : undefined;

  return (
    <div role="group" aria-labelledby={labelId} className="flex flex-col gap-2">
      <span id={labelId} className="text-[13px] font-medium">
        Методичка
      </span>
      <input
        ref={inputRef}
        type="file"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        accept={accept}
        onChange={onFile}
        data-testid="methodology-input"
      />
      {value ? (
        <FileTile
          className={variant === "wizard" ? "py-3.5 pr-4" : undefined}
          name={value.original_name}
          meta={meta}
          action={
            <Button type="button" variant="ghost" onClick={pick} disabled={upload.isPending}>
              {upload.isPending && <Spinner data-icon="inline-start" aria-hidden="true" />}
              Заменить
            </Button>
          }
        />
      ) : (
        <Button type="button" variant="dashed" onClick={pick} disabled={upload.isPending}>
          {upload.isPending ? (
            <Spinner data-icon="inline-start" aria-hidden="true" />
          ) : (
            <UploadIcon data-icon="inline-start" aria-hidden="true" />
          )}
          {upload.isPending ? "Загружаем…" : "Загрузить методичку"}
        </Button>
      )}
      {error && <FieldError>{error}</FieldError>}
      {variant === "wizard" && (
        <span className="text-xs text-muted-foreground">
          По методичке ИИ предложит требования и вопросы на следующих шагах.
          {limit && !value ? ` Форматы: ${limit.extensions.join(", ")}, до ${formatSize(limit.max_size_bytes)}.` : ""}
        </span>
      )}
    </div>
  );
}
