"use client";

import { ListChecksIcon } from "lucide-react"
import { toast } from "sonner";

import { getErrorMessage } from "@/shared/api";
import { useLogout, useRoleGate, type Me, type UserRole } from "@/shared/auth";
import { homeRouteForRole, routes } from "@/shared/config";
import { AppHeader } from "@/shared/ui/app-header";
import { ErrorState, LoadingState } from "@/shared/ui/states";

/** Подпись в шапке: «Анна Сергеевна» / «Дмитрий Алексеев · ИКБО-01-23». */
function headerLabel(me: Me): string {
  return me.group ? `${me.short_name} · ${me.group.name}` : me.short_name;
}

const TEACHER_LINKS = [{ href: routes.teacher.rules(), label: "Правила дисциплин", icon: ListChecksIcon }] as const;

function CabinetHeader({ me }: { me: Me }) {
  const logout = useLogout();
  return (
    <AppHeader
      homeHref={homeRouteForRole(me.role)}
      userLabel={headerLabel(me)}
      userName={me.short_name}
      links={me.role === "teacher" ? TEACHER_LINKS : undefined}
      logoutPending={logout.isPending}
      onLogout={() =>
        logout.mutate(undefined, {
          onError: (error) => toast.error(getErrorMessage(error)),
        })
      }
    />
  );
}

/**
 * Общий layout кабинета: проверка сессии и роли, шапка, контент страницы.
 * Используется в `app/teacher/layout.tsx` и `app/student/layout.tsx`.
 *
 * `children` рендерятся всегда (Next 16 cacheComponents: сегмент страницы не должен выпадать
 * из рендера), но скрыты, пока доступ не подтверждён. Их запросы ждут восстановления сессии
 * в HTTP-клиенте; права всё равно проверяет backend.
 */
export function CabinetLayout({ role, children }: { role: UserRole; children: React.ReactNode }) {
  const gate = useRoleGate(role);
  const ready = gate.state === "ready";
  return (
    <div className="flex min-h-dvh flex-col">
      {ready && <CabinetHeader me={gate.me} />}
      {gate.state === "loading" && <LoadingState fullscreen />}
      {gate.state === "error" && (
        <ErrorState className="m-10" title={gate.title} error={gate.error} onRetry={gate.retry} />
      )}
      <div hidden={!ready} className={ready ? "contents" : undefined}>
        {children}
      </div>
    </div>
  );
}
