import { cn } from "cn"

import { APP_BRAND } from "@/shared/config"

/** Знак «шапочка» из макета (stroke #2B50D8). */
function LogoMark({ className, ...props }: React.ComponentProps<"svg">) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={cn("text-primary", className)}
      {...props}
    >
      <path d="M4 7l8-3 8 3-8 3-8-3z" />
      <path d="M8 9.5V14c0 1.5 2 3 4 3s4-1.5 4-3V9.5" />
    </svg>
  )
}

/**
 * Логотип «Кафедра».
 * - `header` — шапка кабинета: знак 24px, текст 16px;
 * - `auth`   — экран входа: знак 30px, текст 20px.
 */
function Logo({
  size = "header",
  className,
}: {
  size?: "header" | "auth"
  className?: string
}) {
  return (
    <span
      className={cn(
        "flex items-center gap-2.5 font-bold text-foreground",
        size === "header" ? "text-base" : "text-xl",
        className
      )}
    >
      <LogoMark className={size === "header" ? "size-6" : "size-[30px]"} />
      {APP_BRAND}
    </span>
  )
}

export { Logo, LogoMark }
