export type SourceRef = { path: string; start: number | null; end: number | null };

const REF = /^(.+?)(?::(\d+)(?:-(\d+))?)?$/;

/** Ссылка подтверждения на код: `app/server.py:40-52`, `app/server.py:12`, `app/server.py`. */
export function parseSourceRef(ref: string): SourceRef | null {
  const match = REF.exec(ref.trim());
  const path = match?.[1]?.replace(/^(\.\/|\/)+/, "");
  if (!match || !path) return null;
  const start = match[2] ? Number(match[2]) : null;
  const end = match[3] ? Number(match[3]) : start;
  return { path, start, end };
}
