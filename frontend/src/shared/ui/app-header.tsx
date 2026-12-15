"use client"

import Link from "next/link"
import { LogOutIcon } from "lucide-react"
import type { LucideIcon } from "lucide-react"

import { Logo } from "@/shared/ui/logo"
import { Avatar, AvatarFallback } from "@/shared/ui/avatar"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/shared/ui/dropdown-menu"

/** Инициалы для аватара: «Анна Сергеевна» → «АС». */
function getInitials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("")
}

type AppHeaderProps = {
  /** Куда ведёт логотип (главная кабинета). */
  homeHref: string
  /** Подпись справа: «Анна Сергеевна» или «Дмитрий Алексеев · ИКБО-01-23». */
  userLabel: string
  /** Имя для инициалов аватара (без группы). */
  userName: string
  onLogout: () => void
  logoutPending?: boolean
  /** Ссылки меню над «Выйти» (кабинет преподавателя — «Правила дисциплин»). */
  links?: readonly { href: string; label: string; icon: LucideIcon }[]
}

/**
 * Шапка кабинета (одинакова у преподавателя и студента, экраны 1–7, С1–С5):
 * белая, нижняя граница, отступы 14px 40px, логотип слева, имя и аватар справа.
 * Имя с аватаром открывают меню с «Выйти» (в макете выхода нет — стиль меню взят
 * из меню «Действия» экрана 1).
 */
function AppHeader({ homeHref, userLabel, userName, onLogout, logoutPending, links = [] }: AppHeaderProps) {
  return (
    <header className="flex flex-wrap items-center gap-x-8 gap-y-3 border-b border-border bg-card px-5 py-3.5 sm:px-10">
      <Link
        href={homeHref}
        className="rounded-md text-foreground no-underline outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/40"
      >
        <Logo size="header" />
      </Link>

      <DropdownMenu>
        <DropdownMenuTrigger
          className="ml-auto flex min-w-0 cursor-pointer items-center gap-2.5 rounded-lg text-muted-foreground outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/40"
          aria-label={`${userLabel}: меню пользователя`}
        >
          <span className="truncate">{userLabel}</span>
          <Avatar aria-hidden="true">
            <AvatarFallback>{getInitials(userName)}</AvatarFallback>
          </Avatar>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuGroup>
            {links.map(({ href, label, icon: Icon }) => (
              <DropdownMenuItem key={href} asChild>
                <Link href={href} className="text-foreground no-underline">
                  <Icon aria-hidden="true" />
                  {label}
                </Link>
              </DropdownMenuItem>
            ))}
            <DropdownMenuItem onSelect={onLogout} disabled={logoutPending}>
              <LogOutIcon aria-hidden="true" />
              Выйти
            </DropdownMenuItem>
          </DropdownMenuGroup>
        </DropdownMenuContent>
      </DropdownMenu>
    </header>
  )
}

export { AppHeader, getInitials, type AppHeaderProps }
