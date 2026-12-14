"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { draftQuery } from "@/features/assignment-draft";
import { routes } from "@/shared/config";
import { Button } from "@/shared/ui/button";
import { PageContainer, PageHeader } from "@/shared/ui/page";
import { ErrorState, LoadingState } from "@/shared/ui/states";

import { parseStep, WIZARD_STEPS, wizardHref, type WizardStep } from "../model/wizard-steps";
import { BasicsStep } from "./basics-step";
import { QuestionsEditor } from "./questions-step";
import { RequirementsStep } from "./requirements-step";
import { ReviewStep } from "./review-step";
import { WizardStepsNav } from "./wizard-steps-nav";

function StepButtons({ id, back, next }: { id: string; back: WizardStep; next: WizardStep }) {
  return (
    <div className="flex flex-wrap justify-between gap-3">
      <Button variant="outline" asChild>
        <Link href={wizardHref(back, id)} className="text-foreground no-underline">
          Назад
        </Link>
      </Button>
      <Button asChild>
        <Link href={wizardHref(next, id)} className="text-primary-foreground no-underline">
          Далее
        </Link>
      </Button>
    </div>
  );
}

/**
 * Мастер создания работы (экраны 2–5). Шаг и задание — в URL: `?step=1..4&id=…`.
 * Задание создаётся на шаге 1 по «Далее», дальше все правки пишутся в черновик сразу.
 */
export function TeacherAssignmentWizardPage() {
  const params = useSearchParams();
  const id = params.get("id");
  const step = parseStep(params.get("step"), id);
  const draft = useQuery({ ...draftQuery(id ?? ""), enabled: Boolean(id) });
  const { title } = WIZARD_STEPS[step - 1];

  let content: React.ReactNode;
  if (id && draft.isPending) {
    content = <LoadingState label="Загружаем черновик…" />;
  } else if (id && draft.isError) {
    content = (
      <ErrorState
        error={draft.error}
        title="Не удалось открыть черновик работы"
        onRetry={() => void draft.refetch()}
      />
    );
  } else if (step === 1 || !draft.data) {
    content = <BasicsStep key={id ?? "new"} draft={draft.data ?? null} />;
  } else if (step === 2) {
    content = (
      <>
        <RequirementsStep draft={draft.data} />
        <StepButtons id={draft.data.assignment_id} back={1} next={3} />
      </>
    );
  } else if (step === 3) {
    content = (
      <>
        <QuestionsEditor draft={draft.data} />
        <StepButtons id={draft.data.assignment_id} back={2} next={4} />
      </>
    );
  } else {
    content = <ReviewStep draft={draft.data} />;
  }

  return (
    <PageContainer width={step === 1 ? "narrow" : "default"} className="gap-7">
      <PageHeader title={title} breadcrumbs={[{ label: "Работы", href: routes.teacher.home() }, { label: "Новая работа" }]} />
      <WizardStepsNav current={step} id={id} />
      {content}
    </PageContainer>
  );
}
