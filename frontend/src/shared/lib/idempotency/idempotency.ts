import { createUuid } from "@/shared/lib/uuid";

/**
 * Ключ одной пользовательской операции для заголовка `Idempotency-Key`.
 *
 * Повтор той же операции — двойное нажатие или повтор после обрыва связи — получает тот же ключ,
 * и backend возвращает уже созданный результат, а не скрытый дубль. Другие данные формы или
 * завершённая операция (`reset` после успеха) — новый ключ: осознанная пересдача остаётся отдельной попыткой.
 */
export type IdempotencyKeys = {
  keyFor: (payload: unknown) => string;
  reset: () => void;
};

export function createIdempotencyKeys(): IdempotencyKeys {
  let current: { fingerprint: string; key: string } | null = null;
  return {
    keyFor(payload) {
      const fingerprint = JSON.stringify(payload ?? null);
      if (current?.fingerprint !== fingerprint) current = { fingerprint, key: createUuid() };
      return current.key;
    },
    reset() {
      current = null;
    },
  };
}

export const IDEMPOTENCY_HEADER = "Idempotency-Key";
