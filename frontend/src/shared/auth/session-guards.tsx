"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

import { homeRouteForRole, routes } from "@/shared/config";
import { ErrorState, LoadingState } from "@/shared/ui/states";

import type { Me, UserRole } from "./session-api";
import { useMe, useSessionBootstrap } from "./use-session";

/** Куда отправить пользователя: `null` — остаёмся на месте. */
function useRedirect(target: string | null) {
  const router = useRouter();
  useEffect(() => {
    if (target) router.replace(target);
  }, [target, router]);
}

export type RoleGate =
  | { state: "ready"; me: Me }
  | { state: "loading" }
  | { state: "error"; title: string; error: unknown; retry: () => void };

/**
 * Состояние доступа к кабинету роли: нет сессии → `/login`; чужая роль → свой кабинет.
 * В отличие от `RequireRole`, ничего не рендерит: layout сам решает, как показать загрузку,
 * и всегда оставляет `children` в дереве (требование Next 16 cacheComponents — сегмент
 * страницы не должен выпадать из рендера, `docs/messages/instant-unrendered-segment`).
 */
export function useRoleGate(role: UserRole): RoleGate {
  const bootstrap = useSessionBootstrap();
  const me = useMe();

  const target =
    bootstrap.status === "anonymous"
      ? routes.login()
      : me.data && me.data.role !== role
        ? homeRouteForRole(me.data.role)
        : null;
  useRedirect(target);

  if (bootstrap.isError) {
    return { state: "error", title: "Не удалось восстановить сессию", error: bootstrap.error, retry: bootstrap.retry };
  }
  if (me.isError) {
    return { state: "error", title: "Не удалось загрузить профиль", error: me.error, retry: () => void me.refetch() };
  }
  if (me.data && me.data.role === role) return { state: "ready", me: me.data };
  return { state: "loading" };
}

/**
 * Защита кабинета по роли (клиентский layout, без middleware — docs/architecture.md):
 * нет сессии → `/login`; чужая роль → свой кабинет; иначе рендерит `children(me)`.
 * Права всё равно проверяет backend.
 */
export function RequireRole({
  role,
  children,
}: {
  role: UserRole;
  children: (me: Me) => React.ReactNode;
}) {
  const bootstrap = useSessionBootstrap();
  const me = useMe();

  const target =
    bootstrap.status === "anonymous"
      ? routes.login()
      : me.data && me.data.role !== role
        ? homeRouteForRole(me.data.role)
        : null;
  useRedirect(target);

  if (bootstrap.isError) {
    return <ErrorState className="m-10" title="Не удалось восстановить сессию" error={bootstrap.error} onRetry={bootstrap.retry} />;
  }
  if (me.isError) {
    return <ErrorState className="m-10" title="Не удалось загрузить профиль" error={me.error} onRetry={() => void me.refetch()} />;
  }
  if (me.data && me.data.role === role) return <>{children(me.data)}</>;
  return <LoadingState fullscreen />;
}

/**
 * Для страниц без сессии (вход): если пользователь уже вошёл — ведёт в его кабинет.
 * Пока сессия восстанавливается, показывает загрузку, чтобы форма не мигала.
 */
export function GuestOnly({ children }: { children: React.ReactNode }) {
  const bootstrap = useSessionBootstrap();
  const me = useMe();
  useRedirect(me.data ? homeRouteForRole(me.data.role) : null);

  if (bootstrap.status === "anonymous" || bootstrap.isError) return <>{children}</>;
  return <LoadingState fullscreen />;
}

/** Корень `/`: ведёт в кабинет по роли или на вход. */
export function RoleRedirect() {
  const bootstrap = useSessionBootstrap();
  const me = useMe();
  useRedirect(
    bootstrap.status === "anonymous" ? routes.login() : me.data ? homeRouteForRole(me.data.role) : null,
  );
  if (bootstrap.isError) {
    return <ErrorState className="m-10" title="Не удалось восстановить сессию" error={bootstrap.error} onRetry={bootstrap.retry} />;
  }
  return <LoadingState fullscreen />;
}
