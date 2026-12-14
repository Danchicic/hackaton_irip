import type { ApiSchema } from "@/shared/api";

/**
 * Подтверждение — факт от инструмента агента (файл и строки, страница, журнал, тест, HTTP).
 * Формат — `ChatEvidence` (`docs/agents/prd.md`, раздел 8). Тот же формат у `evidence`
 * в результатах требований, но там OpenAPI отдаёт `object[]`, поэтому разбираем через `toEvidence`.
 */
export type Evidence = ApiSchema<"ChatEvidence">;
export type EvidenceKind = Evidence["kind"];

export const EVIDENCE_KIND_LABEL: Record<EvidenceKind, string> = {
  file: "Файл",
  page: "Документ",
  log: "Журнал",
  test: "Тест",
  http: "HTTP",
};

const KINDS = new Set<string>(Object.keys(EVIDENCE_KIND_LABEL));

/** Приводит сырой объект к `Evidence`; неизвестный формат — `null` (его не показываем). */
export function toEvidence(raw: unknown): Evidence | null {
  if (typeof raw !== "object" || raw === null) return null;
  const value = raw as Record<string, unknown>;
  if (typeof value.kind !== "string" || !KINDS.has(value.kind)) return null;
  return {
    id: typeof value.id === "string" ? value.id : String(value.id ?? ""),
    kind: value.kind as EvidenceKind,
    ref: value.ref,
    excerpt: typeof value.excerpt === "string" ? value.excerpt : null,
    run_id: typeof value.run_id === "string" ? value.run_id : null,
  };
}

export function toEvidenceList(raw: readonly unknown[] | null | undefined): Evidence[] {
  return (raw ?? []).map(toEvidence).filter((e): e is Evidence => e !== null);
}

const REF_KEYS = ["path", "file", "lines", "line", "page", "section", "test", "name", "method", "url", "status", "source"];

/**
 * `ref` в контракте не типизирован: строка или объект («services/notes.py:12–40», `{path, lines}`,
 * `{page: 9}`, `{method, url, status}`). Показываем человекочитаемо, без JSON.
 */
export function formatEvidenceRef(ref: unknown): string {
  if (ref === null || ref === undefined) return "";
  if (typeof ref === "string") return ref;
  if (typeof ref === "number" || typeof ref === "boolean") return String(ref);
  if (Array.isArray(ref)) return ref.map(formatEvidenceRef).filter(Boolean).join(", ");
  if (typeof ref === "object") {
    const value = ref as Record<string, unknown>;
    const known = REF_KEYS.filter((key) => value[key] !== undefined && value[key] !== null);
    const keys = known.length > 0 ? known : Object.keys(value);
    return keys
      .map((key) => {
        const part = formatEvidenceRef(value[key]);
        if (!part) return "";
        if (key === "page") return `стр. ${part}`;
        if (key === "line" || key === "lines") return `строки ${part}`;
        return part;
      })
      .filter(Boolean)
      .join(" · ");
  }
  return "";
}
