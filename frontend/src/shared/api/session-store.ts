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
  status: SessionStatus;
  setAccessToken: (token: string) => void;
  clearSession: () => void;
};

export const useSessionStore = create<SessionState>()((set) => ({
  accessToken: null,
  status: "unknown",
  setAccessToken: (token) => set({ accessToken: token, status: "authenticated" }),
  clearSession: () => set({ accessToken: null, status: "anonymous" }),
}));

/** Подписка на смену access-токена вне React (WS-клиент повторяет `auth`). */
export const subscribeToAccessToken = (listener: (token: string | null) => void) =>
  useSessionStore.subscribe((state, prev) => {
    if (state.accessToken !== prev.accessToken) listener(state.accessToken);
  });
