import { Fragment } from "react"
import Link from "next/link"
import { cn } from "cn"

import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/shared/ui/breadcrumb"

/**
 * Ширина контента страницы по макету:
 * - wide   1360px — список работ преподавателя (экран 1);
 * - default 1120px — большинство экранов (6, С1–С3, С5);
 * - medium  880px — редактирование работы (6а, контент 800px);
 * - narrow  760px — формы (мастер шаг 1, С4).
 * Экран 7 и шаги 2–5 мастера используют 1200px и 1120px — передайте `className`.
 */
const WIDTHS = {
  wide: "max-w-[1360px] py-12 gap-7",
  default: "max-w-[1120px] pt-10 pb-12 gap-6",
  medium: "max-w-[880px] pt-10 pb-12 gap-6",
  narrow: "max-w-[760px] pt-10 pb-12 gap-7",
} as const

type PageContainerProps = React.ComponentProps<"main"> & {
  width?: keyof typeof WIDTHS
}

/** `<main>` страницы кабинета: центрирование, боковые отступы 40px (20px на узком экране). */
function PageContainer({ width = "default", className, ...props }: PageContainerProps) {
  return (
    <main
      data-slot="page"
      className={cn("mx-auto flex w-full flex-col px-5 sm:px-10", WIDTHS[width], className)}
      {...props}
    />
  )
}

type Crumb = { label: string; href?: string }

/** Хлебные крошки «Работы / Лабораторная №3»: 15px, серые, разделитель «/». */
function PageBreadcrumbs({ items, className }: { items: Crumb[]; className?: string }) {
  return (
    <Breadcrumb className={className}>
      <BreadcrumbList>
        {items.map((item, index) => {
          const last = index === items.length - 1
          return (
            <Fragment key={`${item.label}-${index}`}>
              <BreadcrumbItem>
                {item.href && !last ? (
                  <BreadcrumbLink asChild>
                    <Link href={item.href}>{item.label}</Link>
                  </BreadcrumbLink>
                ) : (
                  <BreadcrumbPage>{item.label}</BreadcrumbPage>
                )}
              </BreadcrumbItem>
              {!last && <BreadcrumbSeparator />}
            </Fragment>
          )
        })}
      </BreadcrumbList>
    </Breadcrumb>
  )
}

type PageHeaderProps = {
  title: React.ReactNode
  breadcrumbs?: Crumb[]
  /** Строка под заголовком: «Осенний семестр · 4 работы». */
  description?: React.ReactNode
  /** Бейдж рядом с заголовком («Не сдано»). */
  badge?: React.ReactNode
  /** Кнопки справа от заголовка («Редактировать»). */
  actions?: React.ReactNode
  className?: string
}

/** Заголовок страницы: крошки, h1 28px/700, описание и действия. */
function PageHeader({ title, breadcrumbs, description, badge, actions, className }: PageHeaderProps) {
  return (
    <div className={className}>
      {breadcrumbs && breadcrumbs.length > 0 && <PageBreadcrumbs items={breadcrumbs} className="mb-2" />}
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2">
          <PageTitle>{title}</PageTitle>
          {badge}
        </div>
        {actions && <div className="flex flex-none flex-wrap items-center gap-3">{actions}</div>}
      </div>
      {description && <p className="mt-1.5 text-muted-foreground">{description}</p>}
    </div>
  )
}

/** h1 страницы: 28px, 700, межбуквенный -0.01em. */
function PageTitle({ className, ...props }: React.ComponentProps<"h1">) {
  return (
    <h1
      className={cn("m-0 text-[28px] leading-[1.2] font-bold tracking-[-0.01em]", className)}
      {...props}
    />
  )
}

/** Заголовок секции-карточки: 16px/600 (`size="lg"` — 18px, карточки предметов С1). */
function SectionTitle({
  size = "md",
  className,
  ...props
}: React.ComponentProps<"h2"> & { size?: "md" | "lg" }) {
  return (
    <h2
      className={cn("m-0 font-semibold", size === "md" ? "text-base" : "text-lg", className)}
      {...props}
    />
  )
}

/** Подпись-«капс» над группой: «ОТКРЫТЫЕ · 4», «СТАТУС». */
function Eyebrow({ className, ...props }: React.ComponentProps<"h3">) {
  return (
    <h3
      className={cn(
        "m-0 text-xs font-semibold tracking-[0.04em] text-muted-foreground uppercase",
        className
      )}
      {...props}
    />
  )
}

export {
  PageContainer,
  PageHeader,
  PageTitle,
  PageBreadcrumbs,
  SectionTitle,
  Eyebrow,
  type Crumb,
  type PageHeaderProps,
}
