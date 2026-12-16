import {
  aiDetectionTitle,
  aiGenerationCell,
  aiGenerationSummary,
  coverageLines,
  modelText,
  sourceText,
  type AiDetection,
  type AiGenerationStatus,
} from "./ai-detection";

const detection = (overrides: Partial<AiDetection> = {}): AiDetection => ({
  status: "done",
  kind: "code",
  percent: 73,
  probability: 0.734,
  model_id: "azherali/CodeGenDetect-CodeBert",
  model_revision: "0123456789abcdef",
  algorithm_version: "skillproof-code-prep-1+agg-1",
  input_fingerprint: "f".repeat(64),
  commit_sha: "abcdef1234567890",
  coverage: null,
  reason: null,
  attempts: 1,
  checked_at: "2026-12-16T10:00:00Z",
  can_rerun: true,
  ...overrides,
});

describe("aiGenerationCell", () => {
  it("shows numbers including a real 0 % and 100 %", () => {
    expect(aiGenerationCell("done", 0)).toEqual({ text: "0 %", muted: false, partial: false });
    expect(aiGenerationCell("done", 100)).toEqual({ text: "100 %", muted: false, partial: false });
    expect(aiGenerationCell("partial", 41)).toEqual({ text: "41 %", muted: false, partial: true });
  });

  it.each<[AiGenerationStatus, string]>([
    ["pending", "Проверяем"],
    ["running", "Проверяем"],
    ["insufficient_data", "Недостаточно данных"],
    ["unsupported_language", "Язык не поддерживается"],
    ["failed", "Проверка недоступна"],
    ["not_applicable", "—"],
    ["disabled", "—"],
    ["not_checked", "—"],
  ])("shows %s without a number", (status, text) => {
    expect(aiGenerationCell(status, null)).toEqual({ text, muted: true, partial: false });
  });

  it("never shows a number for a state without a result", () => {
    expect(aiGenerationCell("failed", 50).text).toBe("Проверка недоступна");
  });
});

describe("AI detection card texts", () => {
  it("builds the title with the percent or the state", () => {
    expect(aiDetectionTitle(detection())).toBe("Вероятность ИИ-генерации · 73 %");
    expect(aiDetectionTitle(detection({ percent: 0 }))).toBe("Вероятность ИИ-генерации · 0 %");
    expect(aiDetectionTitle(detection({ status: "pending", percent: null }))).toBe("Вероятность ИИ-генерации · Проверяем");
    expect(aiDetectionTitle(detection({ status: "not_checked", percent: null }))).toBe("Вероятность ИИ-генерации · —");
    expect(aiGenerationSummary("insufficient_data", null)).toEqual({ value: "—", caption: "Недостаточно данных" });
  });

  it("names the source and the model revision", () => {
    expect(sourceText(detection())).toBe("Код репозитория, коммит abcdef1");
    expect(sourceText(detection({ kind: "text" }))).toBe("Текст отчёта");
    expect(sourceText(detection({ kind: null }))).toBeNull();
    expect(modelText(detection())).toBe("azherali/CodeGenDetect-CodeBert · 0123456");
    expect(modelText(detection({ model_id: null }))).toBeNull();
  });

  it("describes code coverage with exclusions and unsupported languages", () => {
    const lines = coverageLines(
      detection({
        coverage: {
          code: {
            files_checked: 5,
            languages: [
              { language: "cpp", files: 2 },
              { language: "python", files: 3 },
            ],
            tokens: 1200,
            windows: 4,
            excluded: [
              { reason: "dependency", count: 120, examples: ["node_modules/a.js"] },
              { reason: "template", count: 2, examples: ["main.py"] },
            ],
            unsupported_languages: ["JavaScript (3)"],
            template_applied: true,
          },
          text: null,
        },
      }),
    );
    expect(lines).toEqual([
      "Проверено файлов: 5 (C++ — 2, Python — 3)",
      "Исключено: зависимости — 120, стартовый код задания — 2",
      "Не проверены языки: JavaScript (3)",
    ]);
  });

  it("describes processed share of the text and a truncated source", () => {
    const lines = coverageLines(
      detection({
        kind: "text",
        coverage: {
          code: null,
          text: {
            extracted_chars: 15000,
            sent_chars: 12000,
            processed_chars: 6000,
            processed_share: 0.5,
            source_truncated: true,
            model_truncated: true,
            truncation_reason: "max_windows",
            excluded_methodology_chars: 2500,
            excluded_code_chars: 500,
            methodology_applied: true,
          },
        },
      }),
    ).map((line) => line.replace(/ /g, " "));
    expect(lines[0]).toBe("Обработано 50 % текста, отправленного модели (6 000 из 12 000 символов)");
    expect(lines[1]).toBe("Исключено: методичка — 2 500 симв., блоки кода — 500 симв.");
    expect(lines[2]).toBe("Разбор документа обрезал текст: исходный объём неизвестен");
  });
});
