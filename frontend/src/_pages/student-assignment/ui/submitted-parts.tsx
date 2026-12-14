"use client";

import Link from "next/link";
import { UploadIcon } from "lucide-react";

import { WorkStatusBadge } from "@/entities/student-work";
import type { ApiSchema } from "@/shared/api";
import { routes } from "@/shared/config";
import { formatDateTime } from "@/shared/lib/date";
import { formatFileSize } from "@/shared/lib/file-size";
import { Button } from "@/shared/ui/button";
import { DownloadButton } from "@/shared/ui/download-button";
import { FileTile } from "@/shared/ui/file-tile";
import { NumberedList, NumberedListItem } from "@/shared/ui/numbered-list";
import { Eyebrow, SectionTitle } from "@/shared/ui/page";
import { SectionCard } from "@/shared/ui/section-card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/tabs";

import { MethodologyTile } from "./methodology-tile";

type Submission = ApiSchema<"StudentSubmission">;
type Assignment = ApiSchema<"StudentAssignment">;

/** «https://github.com/d-alekseev/notes-api» → «github.com/d-alekseev/notes-api». */
const displayRepo = (url: string) => url.replace(/^https?:\/\//, "").replace(/\/$/, "");

/** Краткая история попыток: показывается, только если попыток больше одной. */
function AttemptsHistory({ submission, timeZone }: { submission: Submission; timeZone: string }) {
  const attempts = [...submission.attempts].sort((a, b) => b.number - a.number);
  return (
    <div className="mt-1 flex flex-col gap-1 border-t border-border-subtle pt-4">
      <Eyebrow>История попыток</Eyebrow>
      <ol className="m-0 flex list-none flex-col p-0" aria-label="История попыток">
        {attempts.map((attempt) => (
          <li
            key={attempt.number}
            className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-border-subtle py-2.5 last:border-b-0"
          >
            <span>
              <span className="font-medium">Попытка {attempt.number}</span>
              <span className="text-muted-foreground"> · {formatDateTime(attempt.submitted_at, timeZone)}</span>
              {attempt.number === submission.attempt.number && (
                <span className="text-muted-foreground"> · текущая</span>
              )}
            </span>
            <span className="flex items-center gap-3">
              <WorkStatusBadge status={attempt.status} />
              <span className="min-w-[72px] text-right text-[13px] text-muted-foreground">
                {attempt.grade !== null ? (
                  <>
                    оценка <b className="text-foreground">{attempt.grade}</b>
                  </>
                ) : (
                  "без оценки"
                )}
              </span>
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** «Моя работа»: репозиторий с архивом или файл, комментарий, «Загрузить заново», история попыток. */
export function MyWorkCard({
  assignmentId,
  submission,
  timeZone,
}: {
  assignmentId: string;
  submission: Submission;
  timeZone: string;
}) {
  const { attempt } = submission;
  let tile: React.ReactNode = null;
  if (attempt.kind === "github" && attempt.repo_url) {
    const meta = attempt.archive ? `Репозиторий · архив ${formatFileSize(attempt.archive.size_bytes)}` : "Репозиторий";
    tile = (
      <FileTile
        name={
          <a href={attempt.repo_url} target="_blank" rel="noreferrer noopener" className="text-foreground no-underline hover:text-primary hover:underline">
            {displayRepo(attempt.repo_url)}
          </a>
        }
        meta={meta}
        action={
          attempt.archive && (
            <DownloadButton fileId={attempt.archive.id} fileName={attempt.archive.original_name} />
          )
        }
      />
    );
  } else if (attempt.file) {
    tile = (
      <FileTile
        name={attempt.file.original_name}
        meta={`Файл · ${formatFileSize(attempt.file.size_bytes)}`}
        action={<DownloadButton fileId={attempt.file.id} fileName={attempt.file.original_name} />}
      />
    );
  }

  return (
    <section
      aria-labelledby="my-work-title"
      className="flex flex-col gap-3 rounded-xl border border-border bg-card px-6 pt-5 pb-6"
    >
      <SectionTitle id="my-work-title">Моя работа</SectionTitle>
      {tile}
      {attempt.comment && (
        <p className="m-0 text-[13px] whitespace-pre-wrap text-muted-foreground">
          Комментарий преподавателю: <span className="text-foreground">{attempt.comment}</span>
        </p>
      )}
      {submission.can_resubmit && (
        <Button variant="outline" asChild className="self-start">
          <Link href={routes.student.submit(assignmentId)} className="text-foreground no-underline hover:text-foreground">
            <UploadIcon data-icon="inline-start" aria-hidden="true" />
            Загрузить заново
          </Link>
        </Button>
      )}
      {submission.attempts.length > 1 && <AttemptsHistory submission={submission} timeZone={timeZone} />}
    </section>
  );
}

function QuestionList({ items }: { items: { id: string; text: string }[] }) {
  return (
    <NumberedList>
      {items.map((item, index) => (
        <NumberedListItem key={item.id} index={index + 1}>
          {item.text}
        </NumberedListItem>
      ))}
    </NumberedList>
  );
}

/** Вкладки «Общие вопросы» / «Вопросы по моей работе». */
export function QuestionsCard({ submission }: { submission: Submission }) {
  return (
    <section className="rounded-xl border border-border bg-card px-6 pt-2 pb-3">
      <Tabs defaultValue="general" className="gap-0">
        <TabsList aria-label="Вопросы от преподавателя" className="flex-wrap">
          <TabsTrigger value="general">Общие вопросы</TabsTrigger>
          <TabsTrigger value="own">Вопросы по моей работе</TabsTrigger>
        </TabsList>
        <TabsContent value="general" className="pt-3">
          {submission.general_questions.length > 0 ? (
            <>
              <p className="m-0 text-[13px] text-muted-foreground">Открытый пул вопросов к этой работе для всей группы.</p>
              <QuestionList items={submission.general_questions} />
            </>
          ) : (
            <p className="m-0 pb-2 text-[13px] text-muted-foreground">Преподаватель не открыл общие вопросы к этой работе.</p>
          )}
        </TabsContent>
        <TabsContent value="own" className="pt-3">
          {submission.individual_questions.length > 0 ? (
            <>
              <p className="m-0 text-[13px] text-muted-foreground">
                Преподаватель открыл вам вопросы, составленные по вашей работе.
              </p>
              <QuestionList items={submission.individual_questions} />
            </>
          ) : (
            <p className="m-0 pb-2 text-[13px] text-muted-foreground">
              Преподаватель пока не открыл вопросы по вашей работе.
            </p>
          )}
        </TabsContent>
      </Tabs>
    </section>
  );
}

/** «Замечания преподавателя» — только опубликованные преподавателем замечания (отличие от макета, `docs/design/README.md`). */
export function FeedbackCard({ feedback }: { feedback: Submission["feedback"] }) {
  return (
    <SectionCard title="Замечания преподавателя" className="pb-3">
      <NumberedList>
        {feedback.map((item, index) => (
          <NumberedListItem key={item.id} index={index + 1}>
            {item.requirement_text && (
              <div className="text-[13px] text-muted-foreground">Требование: {item.requirement_text}</div>
            )}
            <div className="whitespace-pre-wrap">{item.text}</div>
          </NumberedListItem>
        ))}
      </NumberedList>
    </SectionCard>
  );
}

/** «Оценка»: значение и комментарий преподавателя или «Ещё не выставлена». */
export function GradeCard({ grade, timeZone }: { grade: Submission["grade"]; timeZone: string }) {
  return (
    <SectionCard title="Оценка">
      {grade ? (
        <>
          <div className="mt-2 text-2xl font-bold" aria-label={`Оценка ${grade.value}`}>
            {grade.value}
          </div>
          <p className="m-0 mt-1 text-[13px] text-muted-foreground">
            Выставлена {formatDateTime(grade.graded_at, timeZone)}
          </p>
          {grade.comment && (
            <div className="mt-3 border-t border-border-subtle pt-3">
              <div className="text-[13px] font-medium text-muted-foreground">Комментарий преподавателя</div>
              <p className="m-0 mt-1 whitespace-pre-wrap">{grade.comment}</p>
            </div>
          )}
        </>
      ) : (
        <>
          <div className="mt-2 text-2xl font-bold">Ещё не выставлена</div>
          <p className="m-0 mt-1 text-[13px] text-muted-foreground">
            Оценка и комментарий преподавателя появятся здесь после проверки.
          </p>
        </>
      )}
    </SectionCard>
  );
}

/** Боковая карточка «Задание»: методичка и ссылка на задание с требованиями. */
export function AssignmentAsideCard({ assignment }: { assignment: Assignment }) {
  return (
    <section
      aria-labelledby="task-aside-title"
      className="flex flex-col gap-3 rounded-xl border border-border bg-card px-6 pt-5 pb-6"
    >
      <SectionTitle id="task-aside-title">Задание</SectionTitle>
      {assignment.methodology && <MethodologyTile file={assignment.methodology} />}
      <Link
        href={routes.student.assignmentTask(assignment.id)}
        className="inline-flex min-h-11 items-center self-start font-medium no-underline"
      >
        Открыть задание и требования
      </Link>
    </section>
  );
}
