import type { ApiSchema } from "@/shared/api";

export type AiDetection = ApiSchema<"AiDetection">;
export type AiGenerationStatus = AiDetection["status"];

/** Текст пояснения рядом с числом — дословно из спецификации (`docs/specs/irip-final/04-ai-detection.md`). */
export const AI_EXPLANATION =
  "Модель оценивает сходство с примерами ИИ-генерации. Процент относится к проверенному материалу. По нему нельзя установить авторство или долю сгенерированных строк";

/** Что показать вместо числа, когда процента нет (`ai_generation_percent = null`). */
const STATE_LABEL: Record<AiGenerationStatus, string> = {
  pending: "Проверяем",
  running: "Проверяем",
  done: "",
  partial: "Проверено частично",
  insufficient_data: "Недостаточно данных",
  unsupported_language: "Язык не поддерживается",
  not_applicable: "—",
  disabled: "—",
  not_checked: "—",
  failed: "Проверка недоступна",
};

/** Пояснение в карточке для состояний «—». */
const DASH_NOTE: Partial<Record<AiGenerationStatus, string>> = {
  not_applicable: "Для этого формата сдачи вероятность не рассчитывается",
  disabled: "Детектор выключен в конфигурации",
  not_checked: "Работа сдана до появления расчёта",
};

/** Настоящий `0 %` — число, а не отсутствие расчёта: проверяем `null`, а не «ложность». */
export function percentText(percent: number | null): string | null {
  return percent === null ? null : `${percent} %`;
}

/** Ячейка таблицы студентов: процент или состояние. */
export function aiGenerationCell(status: AiGenerationStatus, percent: number | null): { text: string; muted: boolean; partial: boolean } {
  const value = percentText(percent);
  if (value !== null && (status === "done" || status === "partial")) {
    return { text: value, muted: false, partial: status === "partial" };
  }
  return { text: STATE_LABEL[status] || "—", muted: true, partial: false };
}

/** Значение и подпись карточки-метрики рядом с дубликатом и требованиями. */
export function aiGenerationSummary(status: AiGenerationStatus, percent: number | null): { value: string; caption: string } {
  const value = percentText(percent);
  if (value !== null && (status === "done" || status === "partial")) {
    return { value, caption: status === "partial" ? "Проверено частично" : "" };
  }
  const label = STATE_LABEL[status];
  return { value: "—", caption: label === "—" ? "Не рассчитывается" : label };
}

/** Заголовок блока: «Вероятность ИИ-генерации · 73 %» или состояние. */
export function aiDetectionTitle(detection: AiDetection): string {
  const value = percentText(detection.percent);
  const tail = value !== null && (detection.status === "done" || detection.status === "partial") ? value : STATE_LABEL[detection.status];
  return `Вероятность ИИ-генерации · ${tail || "—"}`;
}

export function dashNote(status: AiGenerationStatus): string | null {
  return DASH_NOTE[status] ?? null;
}

const LANGUAGE: Record<string, string> = { python: "Python", java: "Java", cpp: "C++" };

const EXCLUSION: Record<string, string> = {
  dependency: "зависимости",
  build_artifact: "артефакты сборки",
  vcs: "служебные файлы VCS",
  generated: "сгенерированный код",
  binary: "бинарные файлы",
  template: "стартовый код задания",
  ambiguous_language: "заголовки с неясным языком",
  unsupported_language: "неподдерживаемые языки",
  read_limit: "лимит чтения",
  volume_limit: "лимит объёма",
  empty: "пустые файлы",
  not_source: "не код (README, документация, конфигурация)",
};

const number = new Intl.NumberFormat("ru-RU");

export function sourceText(detection: AiDetection): string | null {
  if (detection.kind === "code") {
    return detection.commit_sha ? `Код репозитория, коммит ${detection.commit_sha.slice(0, 7)}` : "Код репозитория";
  }
  if (detection.kind === "text") return "Текст отчёта";
  return null;
}

export function modelText(detection: AiDetection): string | null {
  if (!detection.model_id) return null;
  return detection.model_revision ? `${detection.model_id} · ${detection.model_revision.slice(0, 7)}` : detection.model_id;
}

/** Строки охвата: что проверено и что исключено. Пустой список — охвата ещё нет. */
export function coverageLines(detection: AiDetection): string[] {
  const code = detection.coverage?.code;
  const text = detection.coverage?.text;
  const lines: string[] = [];
  if (code) {
    const languages = code.languages.map((l) => `${LANGUAGE[l.language] ?? l.language} — ${l.files}`).join(", ");
    lines.push(`Проверено файлов: ${code.files_checked}${languages ? ` (${languages})` : ""}`);
    const excluded = code.excluded.map((e) => `${EXCLUSION[e.reason] ?? e.reason} — ${e.count}`).join(", ");
    if (excluded) lines.push(`Исключено: ${excluded}`);
    if (code.unsupported_languages.length > 0) {
      lines.push(`Не проверены языки: ${code.unsupported_languages.join(", ")}`);
    }
  }
  if (text) {
    if (text.processed_chars !== null && text.processed_share !== null) {
      const share = Math.round(text.processed_share * 100);
      lines.push(
        `Обработано ${share} % текста, отправленного модели (${number.format(text.processed_chars)} из ${number.format(text.sent_chars)} символов)`,
      );
    } else {
      lines.push(`Подготовлено к проверке ${number.format(text.sent_chars)} из ${number.format(text.extracted_chars)} символов`);
    }
    const excluded = [
      text.excluded_methodology_chars > 0 ? `методичка — ${number.format(text.excluded_methodology_chars)} симв.` : null,
      text.excluded_code_chars > 0 ? `блоки кода — ${number.format(text.excluded_code_chars)} симв.` : null,
    ].filter(Boolean);
    if (excluded.length > 0) lines.push(`Исключено: ${excluded.join(", ")}`);
    if (text.source_truncated) lines.push("Разбор документа обрезал текст: исходный объём неизвестен");
  }
  return lines;
}
