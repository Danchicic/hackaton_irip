"use client";

import { useCallback, useRef } from "react";

/**
 * Одна отправка формы за раз. Кнопка становится `disabled` только после перерисовки, а два клика
 * подряд (двойное нажатие, дрожание пальца на телефоне) успевают прийти раньше: второй клик здесь
 * игнорируется, пока первая отправка не завершилась.
 *
 * ```tsx
 * const lock = useSubmitLock();
 * <form onSubmit={lock(form.handleSubmit((values) => mutation.mutateAsync(values).catch(() => undefined)))} />
 * ```
 */
export function useSubmitLock() {
  const busy = useRef(false);
  return useCallback(
    <E extends { preventDefault: () => void }>(handler: (event?: E) => Promise<unknown> | void) =>
      (event?: E) => {
        if (busy.current) {
          event?.preventDefault();
          return;
        }
        busy.current = true;
        void Promise.resolve(handler(event)).finally(() => {
          busy.current = false;
        });
      },
    [],
  );
}
