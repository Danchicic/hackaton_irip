import { create } from "zustand";

/**
 * Состояние сессии клиента.
 * - `accessToken` живёт только в памяти: не в localStorage и не в cookie
 *   (`docs/architecture.md`, «Аутентификация»). Refresh-токен — httpOnly-cookie backend.
 * - `status`: `unknown` — bootstrap ещё не завершён; `authenticated` — есть токен;
 *   `anonymous` — refresh вернул 401, нужен вход.
 * Профиль пользователя (`/api/me`) здесь не хранится: это серверные данные,
 * они живут в кэше TanStack Query (`useMe()` из `@/shared/auth`).
 *
 * Store лежит в `shared/api`, потому что им пользуется HTTP-клиент;
 * компоненты работают с сессией через `@/shared/auth`.
 */
export type SessionStatus = "unknown" | "authenticated" | "anonymous";

type SessionState = {
  accessToken: string | null;
  /** `sub` access-токена — id пользователя. Смена значения — другой пользователь (выход, вход, другая вкладка). */
  subject: string | null;
  status: SessionStatus;
  setAccessToken: (token: string) => void;
  clearSession: () => void;
};

/** `sub` из полезной нагрузки JWT без проверки подписи (её проверяет backend); не JWT — `null`. */
export function tokenSubject(token: string): string | null {
  const payload = token.split(".")[1];
  if (!payload) return null;
  try {
    const json = atob(payload.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(payload.length / 4) * 4, "="));
    const sub: unknown = (JSON.parse(json) as { sub?: unknown }).sub;
    return typeof sub === "string" ? sub : null;
  } catch {
    return null;
  }
}

export const useSessionStore = create<SessionState>()((set) => ({
  accessToken: null,
  subject: null,
  status: "unknown",
  setAccessToken: (token) => set({ accessToken: token, subject: tokenSubject(token), status: "authenticated" }),
  clearSession: () => set({ accessToken: null, subject: null, status: "anonymous" }),
}));

/**
 * Пользователь сессии сменился или сессия закончилась (выход, истёкший refresh, вход другим
 * пользователем в соседней вкладке). Подписчик очищает закрытые данные прежнего пользователя.
 * Первый вход (`null` → пользователь) и обновление токена того же пользователя не считаются сменой.
 */
export const subscribeToUserChange = (listener: () => void) =>
  useSessionStore.subscribe((state, prev) => {
    if (prev.subject !== null && state.subject !== prev.subject) listener();
    else if (prev.accessToken !== null && state.accessToken === null) listener();
  });

/** Подписка на смену access-токена вне React (WS-клиент повторяет `auth`). */
export const subscribeToAccessToken = (listener: (token: string | null) => void) =>
  useSessionStore.subscribe((state, prev) => {
    if (state.accessToken !== prev.accessToken) listener(state.accessToken);
  });
