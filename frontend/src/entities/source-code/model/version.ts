/** «архив 0123456789ab» / «коммит abc1234» — какая версия кода показана. */
export function versionLabel(version: string): string {
  return version.startsWith("sha256:") ? `архив ${version.slice(7, 19)}` : `коммит ${version.slice(0, 7)}`;
}

/** «строки 40–52» / «строка 12». */
export function linesLabel(start: number | null, end: number | null): string | null {
  if (start === null) return null;
  return end && end !== start ? `строки ${start}–${end}` : `строка ${start}`;
}
