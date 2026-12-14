import Link from "next/link";
import { cn } from "cn";

import { WIZARD_STEPS, wizardHref, type WizardStep } from "../model/wizard-steps";

/**
 * Индикатор шагов «1 Основное · 2 Требования · 3 Вопросы · 4 Проверка».
 * Пройденные шаги — ссылки (кружок на голубом фоне), текущий — синий кружок.
 */
export function WizardStepsNav({ current, id }: { current: WizardStep; id: string | null }) {
  return (
    <nav aria-label="Шаги создания работы">
      <ol className="m-0 flex list-none flex-wrap gap-x-7 gap-y-2 p-0">
        {WIZARD_STEPS.map(({ step, label }) => {
          const done = step < current;
          const active = step === current;
          const circle = (
            <span
              aria-hidden="true"
              className={cn(
                "flex size-6 items-center justify-center rounded-full text-xs",
                active && "bg-primary text-primary-foreground",
                done && "bg-primary-soft font-semibold text-primary",
                !active && !done && "border border-input",
              )}
            >
              {step}
            </span>
          );
          return (
            <li
              key={step}
              aria-current={active ? "step" : undefined}
              className={cn("flex items-center gap-2", active ? "font-semibold" : "text-muted-foreground")}
            >
              {done && id ? (
                <Link
                  href={wizardHref(step, id)}
                  className="flex items-center gap-2 rounded-sm text-muted-foreground no-underline hover:text-foreground"
                >
                  {circle}
                  {label}
                </Link>
              ) : (
                <>
                  {circle}
                  {label}
                </>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
