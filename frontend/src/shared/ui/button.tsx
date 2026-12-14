import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"
import { Slot } from "radix-ui"

/**
 * Кнопки макета (docs/design/screens):
 * - default   — синяя основная («Войти», «Далее», «Загрузить работу»);
 * - outline   — белая с серой рамкой («Назад», «Отмена», «Редактировать», «Скачать»);
 * - dashed    — пунктирная на всю ширину («Добавить требование», «Сгенерировать ещё»);
 * - ghost     — текстовая синяя без рамки («Заменить», «Изменить»);
 * - destructive — красный текст (пункт «Удалить»);
 * - link      — ссылка.
 * Высота по умолчанию 44px, радиус 10px. Иконки — `data-icon="inline-start|inline-end"`.
 */
const buttonVariants = cva(
  "group/button inline-flex shrink-0 cursor-pointer items-center justify-center gap-2 rounded-lg border border-transparent text-sm font-semibold whitespace-nowrap transition-colors outline-none select-none focus-visible:ring-3 focus-visible:ring-ring/40 disabled:pointer-events-none disabled:opacity-50 aria-invalid:border-destructive [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-[18px]",
  {
    variants: {
      variant: {
        default:
          "bg-primary text-primary-foreground hover:bg-primary-hover hover:text-primary-foreground",
        outline:
          "border-input bg-card text-foreground hover:bg-muted hover:text-foreground aria-expanded:bg-muted",
        dashed:
          "w-full border-dashed border-input bg-card font-medium text-primary hover:bg-primary-soft hover:text-primary-hover",
        ghost:
          "bg-transparent font-medium text-primary hover:bg-primary-soft hover:text-primary-hover aria-expanded:bg-muted",
        destructive:
          "bg-transparent font-medium text-danger hover:bg-danger-soft hover:text-danger",
        link: "h-auto! px-0! font-medium text-primary hover:text-primary-hover hover:underline underline-offset-4",
      },
      size: {
        default:
          "h-11 px-5 has-data-[icon=inline-start]:pl-4 has-data-[icon=inline-end]:pr-4",
        sm: "h-9 px-3 text-[13px]",
        lg: "h-11 px-6",
        icon: "size-11",
        "icon-sm": "size-9",
      },
    },
    compoundVariants: [
      { variant: "outline", size: "default", className: "px-4 has-data-[icon=inline-start]:pl-3" },
      { variant: "ghost", size: "default", className: "px-3" },
    ],
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
)

function Button({
  className,
  variant = "default",
  size = "default",
  asChild = false,
  ...props
}: React.ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & {
    asChild?: boolean
  }) {
  const Comp = asChild ? Slot.Root : "button"

  return (
    <Comp
      data-slot="button"
      data-variant={variant}
      data-size={size}
      className={cn(buttonVariants({ variant, size, className }))}
      {...props}
    />
  )
}

export { Button, buttonVariants }
