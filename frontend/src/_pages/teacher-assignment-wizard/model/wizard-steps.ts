import { routes } from "@/shared/config";

export const WIZARD_STEPS = [
  { step: 1, label: "Основное", title: "Новая работа" },
  { step: 2, label: "Требования", title: "Требования к работе" },
  { step: 3, label: "Вопросы", title: "Вопросы к защите" },
  { step: 4, label: "Проверка", title: "Проверьте перед публикацией" },
] as const;

export type WizardStep = (typeof WIZARD_STEPS)[number]["step"];

/** `?step=` → номер шага. Без задания (`id`) доступен только шаг 1. */
export function parseStep(raw: string | null, id: string | null): WizardStep {
  const n = Number(raw);
  if (!id || !Number.isInteger(n)) return 1;
  return WIZARD_STEPS.find((s) => s.step === n)?.step ?? 1;
}

/** Ссылка на шаг мастера: шаг и задание живут в URL (`?step=2&id=…`). */
export function wizardHref(step: WizardStep, id?: string | null): string {
  const params = new URLSearchParams({ step: String(step) });
  if (id) params.set("id", id);
  return `${routes.teacher.newAssignment()}?${params.toString()}`;
}
