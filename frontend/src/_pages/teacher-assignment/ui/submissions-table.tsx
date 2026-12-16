import Link from "next/link"

import { AiGenerationCell } from "@/entities/ai-detection"
import { routes } from "@/shared/config"
import { formatDayMonth } from "@/shared/lib/date"
import { Badge } from "@/shared/ui/badge"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table"

import { percentLabel, requirementsCell, type SubmissionRow } from "../model/row-view"

/** Пилюля в ячейке по макету — 24px, без рамки: строка таблицы остаётся 57px. */
const PILL = "border-0"

const COLUMNS = [
  { label: "Студент", width: "w-[30%]" },
  { label: "Сдано", width: "w-[14%]" },
  { label: "Дубликат", width: "w-[14%]" },
  { label: "ИИ-генерация", width: "w-[14%]" },
  { label: "Требования", width: "w-[14%]" },
  { label: "Оценка", width: "w-[14%]" },
] as const

function NotSubmittedRow({ row }: { row: SubmissionRow }) {
  return (
    <TableRow className="text-muted-foreground">
      <TableHead scope="row" className="h-auto py-4 text-sm font-semibold text-muted-foreground">
        {row.student.full_name}
      </TableHead>
      <TableCell>Не сдано</TableCell>
      <TableCell>—</TableCell>
      <TableCell>—</TableCell>
      <TableCell>—</TableCell>
      <TableCell>—</TableCell>
    </TableRow>
  )
}

/**
 * Таблица студентов группы (экран 6): все студенты, включая не сдавших.
 * Дубликат и ИИ-генерация — аналитические сигналы, оценку не меняют (`docs/frontend/prd.md`, раздел 8).
 */
export function SubmissionsTable({ rows, timeZone }: { rows: readonly SubmissionRow[]; timeZone: string }) {
  return (
    <Table containerClassName="max-h-[560px] overflow-y-auto" className="min-w-[900px] table-fixed">
      <TableHeader className="[&_th]:sticky [&_th]:top-0 [&_th]:z-10 [&_th]:bg-card">
        <TableRow>
          {COLUMNS.map((column) => (
            <TableHead key={column.label} scope="col" className={column.width}>
              {column.label}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => {
          const sid = row.submission_id
          if (sid === null) return <NotSubmittedRow key={row.student.id} row={row} />
          const href = routes.teacher.submission(sid)
          const requirements = requirementsCell(row)
          return (
            <TableRow key={row.student.id}>
              <TableHead scope="row" className="h-auto py-4 text-sm font-semibold whitespace-normal text-foreground">
                <Link href={href} className="text-foreground no-underline hover:text-primary">
                  {row.student.full_name}
                </Link>
              </TableHead>
              <TableCell className="text-muted-foreground">
                {row.submitted_at ? formatDayMonth(row.submitted_at, timeZone) : "—"}
              </TableCell>
              <TableCell>
                {row.similarity_level === "high" && row.similarity_percent !== null ? (
                  <Badge variant="danger" className={PILL}>{percentLabel(row.similarity_percent)}</Badge>
                ) : (
                  percentLabel(row.similarity_percent)
                )}
              </TableCell>
              <TableCell>
                <AiGenerationCell status={row.ai_generation_status} percent={row.ai_generation_percent} />
              </TableCell>
              <TableCell>
                {requirements.kind === "badge" ? (
                  <Badge variant={requirements.variant} className={PILL}>{requirements.label}</Badge>
                ) : (
                  <span className="text-muted-foreground">{requirements.label}</span>
                )}
              </TableCell>
              <TableCell>
                {row.grade !== null ? (
                  <span className="font-bold">{row.grade}</span>
                ) : (
                  <Link href={href} className="font-medium no-underline">
                    Оценить
                    <span className="sr-only"> работу: {row.student.full_name}</span>
                  </Link>
                )}
              </TableCell>
            </TableRow>
          )
        })}
      </TableBody>
    </Table>
  )
}
