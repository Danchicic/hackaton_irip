import { Logo } from "@/shared/ui/logo"

/**
 * Каркас экранов без сессии (вход, «Забыли пароль?»): логотип и белая карточка 400px
 * по центру (`00-login.html`: padding 48px 24px, gap 28px, карточка — padding 32px, радиус 16px).
 */
export function AuthScreen({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-7 px-6 py-12">
      <Logo size="auth" />
      <main className="flex w-[400px] max-w-full flex-col gap-5 rounded-2xl border border-border bg-card p-8">
        {children}
      </main>
    </div>
  );
}

export function AuthHeading({ title, description }: { title: string; description?: string }) {
  return (
    <div>
      <h1 className="m-0 text-2xl leading-[1.2] font-bold tracking-[-0.01em]">{title}</h1>
      {description && <p className="mt-1.5 mb-0 text-muted-foreground">{description}</p>}
    </div>
  );
}
