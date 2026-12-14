import { Badge, type BadgeVariant } from "@/shared/ui/badge";

import type { AssignmentStatus } from "../api/assignments";

/** Вычисляемый статус работы (`docs/backend/prd.md` 4.6) → текст и тон макета. */
export const STATUS_VIEW: Record<AssignmentStatus, { label: string; tone: BadgeVariant }> = {
  open: { label: "Идёт приём", tone: "info" },
  reviewing: { label: "На проверке", tone: "warning" },
  done: { label: "Проверено", tone: "success" },
};

export function AssignmentStatusBadge({ status }: { status: AssignmentStatus }) {
  const view = STATUS_VIEW[status];
  return <Badge variant={view.tone}>{view.label}</Badge>;
}
