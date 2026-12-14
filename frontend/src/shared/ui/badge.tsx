import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"
import { Slot } from "radix-ui"

/**
 * Бейдж-«пилюля» макета: padding 3px 10px, 12px, жирный.
 * Тона статусов (docs/design/README.md):
 * - info    — «Идёт приём», «На проверке» у студента;
 * - warning — «На проверке» у преподавателя, «Не сдано», «5 из 6», «1 работа ждёт сдачи»;
 * - success — «Проверено», «Успешно», «6 из 6», «Всё сдано»;
 * - danger  — ошибка, высокий процент дубликата;
 * - neutral — нейтральная пометка.
 * Смысл не передаётся только цветом: в бейдже всегда текст.
 * Какой статус API каким тоном показывать — решает слой выше (entities/pages), не shared.
 */
const badgeVariants = cva(
  "group/badge inline-flex w-fit shrink-0 items-center justify-center gap-1 overflow-hidden rounded-full border border-transparent px-2.5 py-[3px] text-xs leading-[18px] font-semibold whitespace-nowrap focus-visible:ring-3 focus-visible:ring-ring/40 [&>svg]:pointer-events-none [&>svg]:size-3!",
  {
    variants: {
      variant: {
        info: "bg-info-soft text-info",
        warning: "bg-warning-soft text-warning",
        success: "bg-success-soft text-success",
        danger: "bg-danger-soft text-danger font-bold",
        neutral: "bg-muted text-muted-foreground",
        /** Счётчик на кнопке фильтров. */
        count: "min-w-[18px] bg-primary px-[5px] py-0 text-[11px] font-bold text-primary-foreground",
      },
    },
    defaultVariants: {
      variant: "neutral",
    },
  }
)

type BadgeVariant = NonNullable<VariantProps<typeof badgeVariants>["variant"]>

function Badge({
  className,
  variant = "neutral",
  asChild = false,
  ...props
}: React.ComponentProps<"span"> &
  VariantProps<typeof badgeVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "span"

  return (
    <Comp
      data-slot="badge"
      data-variant={variant}
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    />
  )
}

export { Badge, badgeVariants, type BadgeVariant }
