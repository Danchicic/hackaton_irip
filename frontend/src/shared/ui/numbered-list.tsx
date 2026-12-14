import { cn } from "cn"

/**
 * Нумерованный список с разделителями (требования, вопросы: экраны 3, 5, С3, С5).
 * Номер — 13px серый, строка — padding 10px 0, разделитель #EEF0F3.
 */
function NumberedList({ className, ...props }: React.ComponentProps<"ol">) {
  return <ol className={cn("m-0 mt-2 flex list-none flex-col p-0", className)} {...props} />
}

function NumberedListItem({
  index,
  className,
  children,
  ...props
}: React.ComponentProps<"li"> & { index: number }) {
  return (
    <li
      className={cn("flex gap-3 border-b border-border-subtle py-2.5 last:border-b-0", className)}
      {...props}
    >
      <span className="w-4 flex-none text-[13px] text-muted-foreground">{index}</span>
      <div className="min-w-0 flex-1">{children}</div>
    </li>
  )
}

export { NumberedList, NumberedListItem }
