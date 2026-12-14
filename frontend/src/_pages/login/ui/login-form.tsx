"use client";

import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";

import { ApiError } from "@/shared/api";
import type { Me } from "@/shared/auth";
import { useLogin } from "@/shared/auth";
import { routes } from "@/shared/config";
import { applyApiErrors } from "@/shared/lib/form";
import { Alert, AlertDescription } from "@/shared/ui/alert";
import { Button } from "@/shared/ui/button";
import { Field, FieldError, FieldGroup, FieldLabel } from "@/shared/ui/field";
import { Input } from "@/shared/ui/input";
import { Spinner } from "@/shared/ui/spinner";

import { loginSchema, type LoginFormValues } from "../model/login-schema";

/** Ошибка входа (401 `auth.invalid_credentials`) — всегда этим текстом, без подсветки полей. */
const INVALID_CREDENTIALS = "Неверный логин или пароль";

/** Форма входа экрана 0 (`docs/design/screens/00-login.html`). */
export function LoginForm({ onSuccess }: { onSuccess: (me: Me) => void }) {
  const login = useLogin();
  const form = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { login: "", password: "" },
  });
  const { errors } = form.formState;

  const onSubmit = form.handleSubmit((values) =>
    login.mutateAsync(values).then(onSuccess, (error: unknown) => {
      if (error instanceof ApiError && error.status === 401) {
        form.setError("root.server", { type: "server", message: INVALID_CREDENTIALS });
        return;
      }
      applyApiErrors(error, form.setError, { fields: ["login", "password"] });
    }),
  );

  const serverError = errors.root?.server?.message;

  return (
    <form noValidate onSubmit={onSubmit} aria-describedby={serverError ? "login-error" : undefined}>
      <FieldGroup>
        <Field data-invalid={Boolean(errors.login)} className="gap-1.5">
          <FieldLabel htmlFor="l-login">Логин</FieldLabel>
          <Input
            id="l-login"
            type="text"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            aria-invalid={Boolean(errors.login)}
            {...form.register("login")}
          />
          <FieldError errors={[errors.login]} />
        </Field>

        <Field data-invalid={Boolean(errors.password)} className="gap-1.5">
          <FieldLabel htmlFor="l-pass">Пароль</FieldLabel>
          <Input
            id="l-pass"
            type="password"
            autoComplete="current-password"
            aria-invalid={Boolean(errors.password)}
            {...form.register("password")}
          />
          <FieldError errors={[errors.password]} />
        </Field>

        {serverError && (
          <Alert variant="destructive" id="login-error">
            <AlertDescription>{serverError}</AlertDescription>
          </Alert>
        )}

        <Button type="submit" className="w-full" disabled={login.isPending}>
          {login.isPending && <Spinner data-icon="inline-start" aria-hidden="true" />}
          Войти
        </Button>
      </FieldGroup>

      <div className="mt-5 flex justify-center">
        <Link
          href={routes.forgotPassword()}
          className="inline-flex min-h-11 items-center font-medium no-underline"
        >
          Забыли пароль?
        </Link>
      </div>
    </form>
  );
}
