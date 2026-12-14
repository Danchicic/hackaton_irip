import { FileIcon } from "lucide-react"
import { cn } from "cn"

type FileTileProps = {
  name: React.ReactNode
  /** Вторая строка 12px: «Методичка · 14 страниц». */
  meta?: React.ReactNode
  /** Кнопка справа: «Скачать», «Заменить». */
  action?: React.ReactNode
  className?: string
}

/** Плашка файла (методичка, работа студента): иконка, имя, подпись, действие. */
function FileTile({ name, meta, action, className }: FileTileProps) {
  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-3 rounded-[12px] border border-border py-2.5 pr-2.5 pl-4",
        className
      )}
    >
      <FileIcon aria-hidden="true" className="size-[22px] flex-none text-muted-foreground" strokeWidth={1.8} />
      <div className="min-w-0 flex-[1_1_160px]">
        <div className="truncate font-medium">{name}</div>
        {meta && <div className="text-xs text-muted-foreground">{meta}</div>}
      </div>
      {action}
    </div>
  )
}

export { FileTile, type FileTileProps }
