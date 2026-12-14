"use client";

import { useRouter } from "next/navigation";

import { GuestOnly } from "@/shared/auth";
import { homeRouteForRole } from "@/shared/config";

import { AuthHeading, AuthScreen } from "@/shared/ui/auth-screen";
import { LoginForm } from "./login-form";

/** Экран 0 «Вход в систему» (TASK-001). */
export function LoginPage() {
  const router = useRouter();
  return (
    <GuestOnly>
      <AuthScreen>
        <AuthHeading title="Вход в систему" description="Для преподавателей и студентов" />
        <LoginForm onSuccess={(me) => router.replace(homeRouteForRole(me.role))} />
      </AuthScreen>
    </GuestOnly>
  );
}
