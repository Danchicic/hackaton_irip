/**
 * Склонение существительного после числа по правилам русского языка.
 * forms: [одна, две–четыре, пять] — например ["студент", "студента", "студентов"].
 */
export type PluralForms = readonly [one: string, few: string, many: string];

const pluralRules = new Intl.PluralRules("ru-RU");

export function pluralize(count: number, forms: PluralForms): string {
  if (!Number.isInteger(count)) return forms[1];
  switch (pluralRules.select(count)) {
    case "one":
      return forms[0];
    case "few":
      return forms[1];
    default:
      return forms[2];
  }
}

/** «24 студента», «1 работа», «5 работ». */
export function formatCount(count: number, forms: PluralForms): string {
  return `${count} ${pluralize(count, forms)}`;
}

/** Частые формы из макета. Добавляйте сюда новые, чтобы не дублировать. */
export const WORDS = {
  student: ["студент", "студента", "студентов"],
  work: ["работа", "работы", "работ"],
  assignment: ["задание", "задания", "заданий"],
  item: ["пункт", "пункта", "пунктов"],
  day: ["день", "дня", "дней"],
  hour: ["час", "часа", "часов"],
  minute: ["минута", "минуты", "минут"],
  page: ["страница", "страницы", "страниц"],
  question: ["вопрос", "вопроса", "вопросов"],
  requirement: ["требование", "требования", "требований"],
} as const satisfies Record<string, PluralForms>;
