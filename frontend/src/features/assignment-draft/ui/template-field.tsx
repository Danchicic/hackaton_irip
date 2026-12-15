"use client";

import { useId, useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { UploadIcon } from "lucide-react";

import { getErrorMessage } from "@/shared/api";
import { Button } from "@/shared/ui/button";
import { FieldError } from "@/shared/ui/field";
import { FileTile } from "@/shared/ui/file-tile";
import { Spinner } from "@/shared/ui/spinner";

import { fileLimitsQuery, uploadTemplate, type FileInfo } from "../api/draft-api";
import { DRAFT_ERROR_MESSAGES } from "../model/basics-schema";
import { checkFile } from "./methodology-field";

type TemplateFieldProps = {
  value: FileInfo | null;
  onChange: (file: FileInfo | null) => void;
  invalidMessage?: string;
};

/**
 * Поле «Стартовый код»: ZIP с заготовкой, которую получают все студенты.
 * При сравнении сдач совпадения с этим кодом не считаются сходством.
 */
export function TemplateField({ value, onChange, invalidMessage }: TemplateFieldProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const labelId = useId();
  const [localError, setLocalError] = useState<string | null>(null);
  const limits = useQuery(fileLimitsQuery());
  const limit = limits.data?.items.find((l) => l.kind === "template");

  const upload = useMutation({
    mutationFn: uploadTemplate,
    onSuccess: (file) => {
      setLocalError(null);
      onChange({
        id: file.id,
        original_name: file.original_name,
        content_type: file.content_type,
        size_bytes: file.size_bytes,
        page_count: null,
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
  const error = localError ?? invalidMessage;

  return (
    <div role="group" aria-labelledby={labelId} className="flex flex-col gap-2">
      <span id={labelId} className="text-[13px] font-medium">
        Стартовый код
      </span>
      <input
        ref={inputRef}
        type="file"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        accept=".zip,application/zip"
        onChange={onFile}
        data-testid="template-input"
      />
      {value ? (
        <FileTile
          name={value.original_name}
          meta="ZIP · исключается при сравнении"
          action={
            <span className="flex gap-1">
              <Button type="button" variant="ghost" onClick={pick} disabled={upload.isPending}>
                {upload.isPending && <Spinner data-icon="inline-start" aria-hidden="true" />}
                Заменить
              </Button>
              <Button type="button" variant="ghost" onClick={() => onChange(null)} disabled={upload.isPending}>
                Убрать
              </Button>
            </span>
          }
        />
      ) : (
        <Button type="button" variant="dashed" onClick={pick} disabled={upload.isPending}>
          {upload.isPending ? (
            <Spinner data-icon="inline-start" aria-hidden="true" />
          ) : (
            <UploadIcon data-icon="inline-start" aria-hidden="true" />
          )}
          {upload.isPending ? "Загружаем…" : "Загрузить стартовый код (ZIP)"}
        </Button>
      )}
      {error && <FieldError>{error}</FieldError>}
      <span className="text-xs text-muted-foreground">
        Необязательно. Заготовка, которую получают все студенты: при сравнении решений её код не считается совпадением.
      </span>
    </div>
  );
}
