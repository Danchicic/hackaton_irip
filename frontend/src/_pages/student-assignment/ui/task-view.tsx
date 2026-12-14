"use client";

import Link from "next/link";
import { UploadIcon } from "lucide-react";

import { FORMAT_LABEL, FORMAT_PHRASE, shortAssignmentTitle, WorkStatusBadge } from "@/entities/student-work";
import type { ApiSchema } from "@/shared/api";
import { useTimeZone } from "@/shared/auth";
import { routes } from "@/shared/config";
import { formatDayMonth, formatDeadline, formatTimeLeft } from "@/shared/lib/date";
import { BackButton } from "@/shared/ui/back-button";
import { Button } from "@/shared/ui/button";
import { NumberedList, NumberedListItem } from "@/shared/ui/numbered-list";
import { PageHeader, SectionTitle } from "@/shared/ui/page";
import { SectionCard } from "@/shared/ui/section-card";

import { MethodologyTile } from "./methodology-tile";

type Assignment = ApiSchema<"StudentAssignment">;

function InfoRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3 border-b border-border-subtle py-2.5 last:border-b-0">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="m-0 text-right font-medium">{children}</dd>
    </div>
  );
}

/** Боковая карточка «Сдача работы»: дедлайн, остаток времени, формат, кнопка сдачи. */
function SubmitAside({ assignment, timeZone }: { assignment: Assignment; timeZone: string }) {
  const left = formatTimeLeft(assignment.deadline_at);
  const submitted = assignment.submission !== null;
  return (
    <aside
      aria-labelledby="submit-aside-title"
      className="flex min-w-0 flex-[1_1_370px] flex-col gap-4 rounded-xl border border-border bg-card px-6 pt-5 pb-6"
    >
      <SectionTitle id="submit-aside-title">Сдача работы</SectionTitle>
      <dl className="m-0 flex flex-col">
        <InfoRow label="Дедлайн">{formatDeadline(assignment.deadline_at, timeZone)}</InfoRow>
        <InfoRow label="Осталось">{left ?? <span className="text-danger">Срок истёк</span>}</InfoRow>
        <InfoRow label="Формат">{FORMAT_LABEL[assignment.submission_format]}</InfoRow>
      </dl>
      {assignment.can_submit ? (
        <Button asChild>
          <Link href={routes.student.submit(assignment.id)} className="text-primary-foreground no-underline hover:text-primary-foreground">
            <UploadIcon data-icon="inline-start" aria-hidden="true" />
            {submitted ? "Загрузить заново" : "Загрузить работу"}
          </Link>
        </Button>
      ) : (
        <>
          <Button disabled>
            <UploadIcon data-icon="inline-start" aria-hidden="true" />
            Загрузить работу
          </Button>
          <p className="m-0 text-[13px] text-muted-foreground">
            Срок сдачи прошёл. Чтобы сдать работу, попросите преподавателя продлить дедлайн.
          </p>
        </>
      )}
    </aside>
  );
}

/** Экраны С3, С3а — работа до сдачи: задание, требования, открытые вопросы, сдача. */
export function TaskView({ assignment }: { assignment: Assignment }) {
  const timeZone = useTimeZone();
  const submitted = assignment.submission !== null;

  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: "Предметы", href: routes.student.home() },
          { label: assignment.discipline.name, href: routes.student.discipline(assignment.discipline.id) },
          { label: shortAssignmentTitle(assignment.title) },
        ]}
        title={assignment.title}
        badge={<WorkStatusBadge status={assignment.status} />}
        description={`Дедлайн ${formatDayMonth(assignment.deadline_at, timeZone)} · ${FORMAT_PHRASE[assignment.submission_format]}`}
      />
      <div className="flex flex-wrap items-start gap-6">
        <div className="flex min-w-0 flex-[999_1_560px] flex-col gap-6">
          <SectionCard title="Задание">
            {assignment.methodology ? (
              <MethodologyTile file={assignment.methodology} />
            ) : (
              <p className="m-0 mt-2 text-muted-foreground">Преподаватель не приложил методичку.</p>
            )}
          </SectionCard>
          <SectionCard title="Требования" className="pb-3">
            {assignment.requirements.length > 0 ? (
              <NumberedList>
                {assignment.requirements.map((requirement, index) => (
                  <NumberedListItem key={requirement.id} index={index + 1}>
                    {requirement.text}
                  </NumberedListItem>
                ))}
              </NumberedList>
            ) : (
              <p className="m-0 mt-2 mb-3 text-muted-foreground">Требований нет.</p>
            )}
          </SectionCard>
          {assignment.open_pool_visible && assignment.open_questions.length > 0 && (
            <SectionCard title="Вопросы от преподавателя" className="pb-3">
              <NumberedList>
                {assignment.open_questions.map((question, index) => (
                  <NumberedListItem key={question.id} index={index + 1}>
                    {question.text}
                  </NumberedListItem>
                ))}
              </NumberedList>
            </SectionCard>
          )}
        </div>
        <SubmitAside assignment={assignment} timeZone={timeZone} />
      </div>
      <BackButton
        href={submitted ? routes.student.assignment(assignment.id) : routes.student.discipline(assignment.discipline.id)}
      />
    </>
  );
}
