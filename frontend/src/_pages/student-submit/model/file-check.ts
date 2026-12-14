import type { ApiSchema } from "@/shared/api";
import { formatFileSize } from "@/shared/lib/file-size";

type FileLimit = ApiSchema<"FileLimit">;

const normalizeExt = (ext: string) => (ext.startsWith(".") ? ext : `.${ext}`).toLowerCase();

/** «PDF, DOCX или TXT». */
export function describeExtensions(limit: FileLimit): string {
  const names = limit.extensions.map((ext) => normalizeExt(ext).slice(1).toUpperCase());
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} или ${names.at(-1)}`;
}

/** `accept` для `<input type="file">`: расширения и MIME-типы из `GET /api/files/limits`. */
export function acceptAttribute(limit: FileLimit | undefined): string | undefined {
  if (!limit) return undefined;
  return [...limit.extensions.map(normalizeExt), ...limit.content_types].join(",");
}

/**
 * Проверка файла до загрузки по ограничениям backend. Возвращает текст ошибки или `null`.
 * Окончательно тип и размер проверяет сервер (`413 file.too_large`, `415 file.unsupported_type`).
 */
export function checkFile(file: File, limit: FileLimit | undefined): string | null {
  if (file.size === 0) return "Файл пустой";
  if (!limit) return null;
  const name = file.name.toLowerCase();
  const allowed = limit.extensions.map(normalizeExt);
  if (allowed.length > 0 && !allowed.some((ext) => name.endsWith(ext))) {
    return `Этот тип файла не поддерживается. Загрузите ${describeExtensions(limit)}`;
  }
  if (file.size > limit.max_size_bytes) {
    return `Файл больше ${formatFileSize(limit.max_size_bytes)}`;
  }
  return null;
}
