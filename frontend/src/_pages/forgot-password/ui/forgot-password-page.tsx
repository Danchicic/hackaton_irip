import Link from "next/link";
import { ArrowLeftIcon } from "lucide-react";

import { routes } from "@/shared/config";
import { AuthHeading, AuthScreen } from "@/shared/ui/auth-screen";
import { Button } from "@/shared/ui/button";

/**
 * «Забыли пароль?» — статическая инструкция: в первой версии пароль сбрасывает
 * администратор через CLI (`docs/design/README.md`, отличия; `docs/backend/prd.md` 5.1).
 */
export function ForgotPasswordPage() {
  return (
    <AuthScreen>
      <AuthHeading title="Восстановление пароля" description="Пароль сбрасывает администратор кафедры." />
      <ol className="m-0 flex list-decimal flex-col gap-2 pl-5">
        <li>Обратитесь к администратору кафедры или в деканат.</li>
        <li>Назовите свой логин и учебную группу.</li>
        <li>Получите временный пароль и войдите с ним в систему.</li>
      </ol>
      <Button variant="outline" asChild className="w-full">
        <Link href={routes.login()} className="text-foreground no-underline hover:text-foreground">
          <ArrowLeftIcon data-icon="inline-start" aria-hidden="true" />
          Вернуться ко входу
        </Link>
      </Button>
    </AuthScreen>
  );
}
