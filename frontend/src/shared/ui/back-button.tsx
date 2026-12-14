import Link from "next/link"
import { ArrowLeftIcon } from "lucide-react"

import { Button } from "@/shared/ui/button"

/** Кнопка «Назад» внизу страниц (экраны 6, 7, С2, С3, С5): ведёт на `href`. */
function BackButton({ href, children = "Назад" }: { href: string; children?: React.ReactNode }) {
  return (
    <div className="flex">
      <Button variant="outline" asChild className="pl-3 hover:text-foreground">
        <Link href={href} className="text-foreground no-underline">
          <ArrowLeftIcon data-icon="inline-start" aria-hidden="true" />
          {children}
        </Link>
      </Button>
    </div>
  )
}

export { BackButton }
