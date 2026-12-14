/**
 * Форматирование дат API (UTC, ISO 8601) в часовом поясе пользователя
 * (`timezone` из `/api/me`, `docs/backend/prd.md` 3.4).
 * Все функции чистые: часовой пояс передаётся явно.
 * В компонентах берите его из `useTimeZone()` (`@/shared/auth`).
 */
import { formatCount, WORDS } from "../plural";

type DateInput = string | Date;

const toDate = (value: DateInput): Date =>
  value instanceof Date ? value : new Date(value);

const cache = new Map<string, Intl.DateTimeFormat>();

function formatter(timeZone: string, options: Intl.DateTimeFormatOptions) {
  const key = `${timeZone}|${JSON.stringify(options)}`;
  let fmt = cache.get(key);
  if (!fmt) {
    fmt = new Intl.DateTimeFormat("ru-RU", { timeZone, ...options });
    cache.set(key, fmt);
  }
  return fmt;
}

/** «18 декабря» — таблицы и подзаголовки. */
export function formatDayMonth(value: DateInput, timeZone: string): string {
  return formatter(timeZone, { day: "numeric", month: "long" }).format(toDate(value));
}

/** «18 декабря 2026» — сводка перед публикацией. */
export function formatFullDate(value: DateInput, timeZone: string): string {
  return formatter(timeZone, { day: "numeric", month: "long", year: "numeric" })
    .format(toDate(value))
    .replace(/\s?г\.$/, "");
}

/** «21:14». */
export function formatTime(value: DateInput, timeZone: string): string {
  return formatter(timeZone, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(
    toDate(value),
  );
}

/** «18 декабря, 23:59» — срок сдачи (экран С3). */
export function formatDeadline(value: DateInput, timeZone: string): string {
  return `${formatDayMonth(value, timeZone)}, ${formatTime(value, timeZone)}`;
}

/** «9 декабря в 21:14» — момент сдачи (экраны 7, С5). */
export function formatDateTime(value: DateInput, timeZone: string): string {
  return `${formatDayMonth(value, timeZone)} в ${formatTime(value, timeZone)}`;
}

/** «18.12.2026» — значение поля «Дедлайн» из `deadline_date` (`YYYY-MM-DD`). */
export function isoDateToInput(isoDate: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate);
  if (!match) return "";
  const [, y, m, d] = match;
  return `${d}.${m}.${y}`;
}

/**
 * «18.12.2026» → «2026-12-18» для `deadline_date`. Возвращает `null`,
 * если дата не существует (например, 31.02.2026).
 */
export function inputToIsoDate(input: string): string | null {
  const match = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(input.trim());
  if (!match) return null;
  const [, d, m, y] = match;
  const date = new Date(Date.UTC(Number(y), Number(m) - 1, Number(d)));
  if (
    date.getUTCFullYear() !== Number(y) ||
    date.getUTCMonth() !== Number(m) - 1 ||
    date.getUTCDate() !== Number(d)
  ) {
    return null;
  }
  return `${y}-${m}-${d}`;
}

/** Календарная дата `YYYY-MM-DD` момента в часовом поясе. */
export function toZonedIsoDate(value: DateInput, timeZone: string): string {
  // en-CA даёт формат YYYY-MM-DD
  return new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(toDate(value));
}

/**
 * «6 дней», «1 день», «5 часов», «менее минуты» — сколько осталось до момента.
 * Для прошедшего момента возвращает `null`.
 */
export function formatTimeLeft(deadline: DateInput, now: DateInput = new Date()): string | null {
  const ms = toDate(deadline).getTime() - toDate(now).getTime();
  if (ms <= 0) return null;
  const minutes = Math.floor(ms / 60_000);
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);
  if (days >= 1) return formatCount(days, WORDS.day);
  if (hours >= 1) return formatCount(hours, WORDS.hour);
  if (minutes >= 1) return formatCount(minutes, WORDS.minute);
  return "менее минуты";
}
