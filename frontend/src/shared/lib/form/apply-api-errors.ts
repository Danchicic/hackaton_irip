import type { FieldValues, Path, UseFormSetError } from "react-hook-form";

import { ApiError, getErrorMessage } from "@/shared/api";

type Options<T extends FieldValues> = {
  /** Поля формы, которые можно подсветить. Остальные ошибки уйдут в `root.server`. */
  fields: readonly Path<T>[];
  /** Переименование: ключ из `errors` API → поле формы (`{ deadline_date: "deadline" }`). */
  fieldMap?: Partial<Record<string, Path<T>>>;
  /** Тексты экрана по `code` Problem Details. */
  messages?: Record<string, string>;
};

/**
 * Раскладывает ошибку API по форме React Hook Form:
 * `errors` Problem Details → `setError(field)`, остальное → `setError("root.server")`
 * с понятным текстом по `code`. Показывайте `formState.errors.root?.server?.message`
 * над кнопкой отправки.
 * Возвращает `true`, если подсвечено хотя бы одно поле.
 */
export function applyApiErrors<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
  { fields, fieldMap, messages }: Options<T>,
): boolean {
  let applied = false;
  if (error instanceof ApiError) {
    for (const [key, list] of Object.entries(error.fieldErrors)) {
      const name = fieldMap?.[key] ?? (fields.includes(key as Path<T>) ? (key as Path<T>) : undefined);
      if (!name || !list.length) continue;
      setError(name, { type: "server", message: list.join(". ") }, { shouldFocus: !applied });
      applied = true;
    }
  }
  if (!applied) {
    setError("root.server", { type: "server", message: getErrorMessage(error, messages) });
  }
  return applied;
}
