/**
 * Размер файла по-русски: «1,2 МБ», «640 КБ», «12 Б» (экраны С4а, С5, С5а).
 * Основание 1024, одна цифра после запятой для КБ и больше; «,0» отбрасывается.
 */
const UNITS = ["Б", "КБ", "МБ", "ГБ"] as const;

const numberFormat = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });

export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const rounded = unit === 0 ? Math.round(value) : Math.round(value * 10) / 10;
  // 1023,96 КБ округляется до 1024 — показываем как 1 МБ
  if (rounded >= 1024 && unit < UNITS.length - 1) return `1 ${UNITS[unit + 1]}`;
  return `${numberFormat.format(rounded)} ${UNITS[unit]}`;
}
