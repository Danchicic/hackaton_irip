"use client";

import { useId, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { UploadIcon } from "lucide-react";
import { cn } from "cn";

import { getErrorMessage, type ApiSchema } from "@/shared/api";
import { formatFileSize } from "@/shared/lib/file-size";
import { formatCount, WORDS } from "@/shared/lib/plural";
import { Button } from "@/shared/ui/button";
import { FileTile } from "@/shared/ui/file-tile";
import { Progress } from "@/shared/ui/progress";

import { uploadSubmissionFile } from "../api/files";
import { acceptAttribute, checkFile, describeExtensions } from "../model/file-check";

type UploadedFile = ApiSchema<"UploadedFile">;
type FileLimit = ApiSchema<"FileLimit">;

const UPLOAD_ERRORS: Record<string, string> = {
  "file.too_large": "Файл слишком большой",
  "file.unsupported_type": "Этот тип файла не поддерживается: загрузите PDF, DOCX или TXT",
};

type FileUploadFieldProps = {
  /** Ограничения `kind=submission` из `GET /api/files/limits`. */
  limit: FileLimit | undefined;
  /** Новый `file_id` после загрузки или `""` после удаления. */
  onChange: (fileId: string) => void;
  /** Ошибка загрузки — показывает форма у поля. */
  onError: (message: string) => void;
  invalid?: boolean;
  describedBy?: string;
};

/**
 * Поле «Файл работы» (С4а): зона перетаскивания, «Выбрать файл», загрузка `POST /api/files`
 * с прогрессом, «Удалить» и замена выбором нового файла.
 * Файл, удалённый до отправки, backend уберёт сам (`reap_orphan_files`).
 */
export function FileUploadField({ limit, onChange, onError, invalid, describedBy }: FileUploadFieldProps) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState(0);
  const [uploaded, setUploaded] = useState<UploadedFile | null>(null);

  const upload = useMutation({
    mutationFn: ({ file, signal }: { file: File; signal: AbortSignal }) =>
      uploadSubmissionFile(file, setProgress, signal),
    onSuccess: (file) => {
      setUploaded(file);
      onChange(file.id);
    },
    onError: (error, { signal }) => {
      // отменённая загрузка (замена файла, «Отменить») — не ошибка
      if (signal.aborted) return;
      onError(getErrorMessage(error, UPLOAD_ERRORS));
    },
  });

  const start = (file: File) => {
    abortRef.current?.abort();
    setUploaded(null);
    onChange("");
    const problem = checkFile(file, limit);
    if (problem) {
      upload.reset();
      onError(problem);
      return;
    }
    const controller = new AbortController();
    abortRef.current = controller;
    setProgress(0);
    upload.mutate({ file, signal: controller.signal });
  };

  const clear = () => {
    abortRef.current?.abort();
    abortRef.current = null;
    upload.reset();
    setUploaded(null);
    onChange("");
  };

  const uploadingFile = upload.isPending ? upload.variables?.file : undefined;

  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={inputId} className="text-[13px] font-medium">
        Файл работы
      </label>
      <div
        className={cn(
          "flex flex-col items-center gap-3 rounded-[12px] border border-dashed border-input px-4 py-7 text-center transition-colors",
          dragging && "border-primary bg-primary-soft",
          invalid && !dragging && "border-destructive",
        )}
        onDragEnter={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragOver={(e) => {
          e.preventDefault();
          e.dataTransfer.dropEffect = "copy";
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
        }}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const file = e.dataTransfer.files[0];
          if (file) start(file);
        }}
      >
        <div className="text-muted-foreground">Перетащите файл сюда</div>
        <Button type="button" variant="outline" onClick={() => inputRef.current?.click()}>
          <UploadIcon data-icon="inline-start" aria-hidden="true" />
          {uploaded || uploadingFile ? "Выбрать другой файл" : "Выбрать файл"}
        </Button>
        {limit && (
          <div className="text-xs text-muted-foreground">
            {describeExtensions(limit)}, до {formatFileSize(limit.max_size_bytes)}
          </div>
        )}
        <input
          ref={inputRef}
          id={inputId}
          type="file"
          className="sr-only"
          tabIndex={-1}
          accept={acceptAttribute(limit)}
          aria-invalid={invalid}
          aria-describedby={describedBy}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (file) start(file);
          }}
        />
      </div>

      {uploadingFile && (
        <FileTile
          name={uploadingFile.name}
          meta={
            <span className="flex flex-col gap-1.5 pt-1">
              <span aria-live="polite">Загрузка… {progress} %</span>
              <Progress value={progress} aria-label="Загрузка файла" className="max-w-[320px]" />
            </span>
          }
          action={
            <Button type="button" variant="ghost" onClick={clear}>
              Отменить
            </Button>
          }
        />
      )}
      {uploaded && (
        <FileTile
          name={uploaded.original_name}
          meta={`${uploaded.page_count !== null ? formatCount(uploaded.page_count, WORDS.page) : formatFileSize(uploaded.size_bytes)} · загружен`}
          action={
            <Button type="button" variant="ghost" onClick={clear} aria-label={`Удалить ${uploaded.original_name}`}>
              Удалить
            </Button>
          }
        />
      )}
    </div>
  );
}
