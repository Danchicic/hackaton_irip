import { useId } from "react"

import { cn } from "cn"

import { SectionTitle } from "@/shared/ui/page"

type SectionCardProps = Omit<React.ComponentProps<"section">, "title"> & {
  title?: React.ReactNode
  /** Справа от заголовка: «6 пунктов», «видны студентам», кнопка «Изменить». */
  aside?: React.ReactNode
  /** `lg` — заголовок 18px (карточки предметов, «Основное» на 6а). */
  titleSize?: "md" | "lg"
}

/**
 * Белая секция макета: рамка #E4E7EC, радиус 14px, отступы 20px 24px 24px,
 * заголовок 16px/600. Основной контейнер содержимого на экранах кабинетов.
 * Для произвольной карточки без заголовка используйте `Card` из `@/shared/ui/card`.
 */
function SectionCard({ title, aside, titleSize = "md", className, children, ...props }: SectionCardProps) {
  // Секция с заголовком — именованная область (landmark) для скринридеров и навигации по ролям.
  const titleId = useId()
  return (
    <section
      data-slot="section-card"
      aria-labelledby={title && !props["aria-label"] ? titleId : undefined}
      className={cn("rounded-xl border border-border bg-card px-6 pt-5 pb-6", className)}
      {...props}
    >
      {(title || aside) && (
        <div className="flex items-baseline justify-between gap-3">
          {title && (
            <SectionTitle id={titleId} size={titleSize}>
              {title}
            </SectionTitle>
          )}
          {aside && <div className="text-[13px] text-muted-foreground">{aside}</div>}
        </div>
      )}
      {children}
    </section>
  )
}

export { SectionCard, type SectionCardProps }
