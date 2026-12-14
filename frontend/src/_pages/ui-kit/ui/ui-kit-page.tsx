"use client";

import { DownloadIcon, PencilIcon, PlusIcon, UploadIcon, WandSparklesIcon } from "lucide-react";

import { AppHeader } from "@/shared/ui/app-header";
import { BackButton } from "@/shared/ui/back-button";
import { Badge } from "@/shared/ui/badge";
import { Button } from "@/shared/ui/button";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/shared/ui/field";
import { FileTile } from "@/shared/ui/file-tile";
import { Input } from "@/shared/ui/input";
import { NativeSelect, NativeSelectOption } from "@/shared/ui/native-select";
import { NumberedList, NumberedListItem } from "@/shared/ui/numbered-list";
import { Eyebrow, PageContainer, PageHeader } from "@/shared/ui/page";
import { Progress } from "@/shared/ui/progress";
import { SectionCard } from "@/shared/ui/section-card";
import { EmptyState, ErrorState, ListSkeleton, LoadingState } from "@/shared/ui/states";
import { Switch } from "@/shared/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/shared/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/shared/ui/tabs";
import { Textarea } from "@/shared/ui/textarea";

const noop = () => undefined;

/**
 * Витрина общих компонентов (только `next dev`, маршрут `/ui-kit`).
 * Смотрите здесь, как выглядят компоненты `shared/ui` по макету, прежде чем верстать экран.
 */
export function UiKitPage() {
  return (
    <div className="flex min-h-dvh flex-col gap-6 pb-20">
      <AppHeader homeHref="/ui-kit" userLabel="Анна Сергеевна" userName="Анна Сергеевна" onLogout={noop} />
      <AppHeader
        homeHref="/ui-kit"
        userLabel="Дмитрий Алексеев · ИКБО-01-23"
        userName="Дмитрий Алексеев"
        onLogout={noop}
      />

      <PageContainer>
        <PageHeader
          breadcrumbs={[{ label: "Работы", href: "/ui-kit" }, { label: "Лабораторная №3" }]}
          title="Лабораторная №3 · REST API сервиса заметок"
          badge={<Badge variant="warning">Не сдано</Badge>}
          description="Веб-разработка · ИКБО-01-23 · дедлайн 18 декабря · сдача ссылкой на GitHub"
          actions={
            <Button variant="outline">
              <PencilIcon data-icon="inline-start" aria-hidden="true" />
              Редактировать
            </Button>
          }
        />

        <SectionCard title="Кнопки">
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button>
              <PlusIcon data-icon="inline-start" aria-hidden="true" />
              Загрузить работу
            </Button>
            <Button>Далее</Button>
            <Button variant="outline">Отмена</Button>
            <Button variant="outline">
              <DownloadIcon data-icon="inline-start" aria-hidden="true" />
              Скачать
            </Button>
            <Button variant="ghost">Заменить</Button>
            <Button variant="destructive">Удалить</Button>
            <Button variant="link">Открыть задание и требования</Button>
            <Button disabled>
              <UploadIcon data-icon="inline-start" aria-hidden="true" />
              Недоступно
            </Button>
          </div>
          <div className="mt-3 flex flex-col gap-3">
            <Button variant="dashed">Добавить требование</Button>
            <Button variant="dashed">
              <WandSparklesIcon data-icon="inline-start" aria-hidden="true" />
              Сгенерировать ещё
            </Button>
          </div>
        </SectionCard>

        <SectionCard title="Бейджи статусов">
          <div className="mt-4 flex flex-wrap gap-2">
            <Badge variant="info">Идёт приём</Badge>
            <Badge variant="warning">На проверке</Badge>
            <Badge variant="success">Проверено</Badge>
            <Badge variant="danger">61 %</Badge>
            <Badge variant="neutral">Черновик</Badge>
            <Badge variant="count">2</Badge>
          </div>
        </SectionCard>

        <SectionCard title="Поля">
          <FieldGroup className="mt-4">
            <Field>
              <FieldLabel htmlFor="k-name">Название</FieldLabel>
              <Input id="k-name" defaultValue="Лабораторная №3 · REST API сервиса заметок" />
            </Field>
            <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-4">
              <Field>
                <FieldLabel htmlFor="k-course">Дисциплина</FieldLabel>
                <NativeSelect id="k-course">
                  <NativeSelectOption>Веб-разработка</NativeSelectOption>
                  <NativeSelectOption>Базы данных</NativeSelectOption>
                </NativeSelect>
              </Field>
              <Field data-invalid>
                <FieldLabel htmlFor="k-deadline">Дедлайн</FieldLabel>
                <Input id="k-deadline" defaultValue="31.02.2026" aria-invalid />
                <FieldError>Такой даты нет</FieldError>
              </Field>
            </div>
            <Field>
              <FieldLabel htmlFor="k-repo">Ссылка на репозиторий GitHub</FieldLabel>
              <Input id="k-repo" placeholder="https://github.com/…" />
              <FieldDescription>
                Репозиторий должен быть открыт для чтения — агент развернёт его на виртуальной машине.
              </FieldDescription>
            </Field>
            <Field>
              <FieldLabel htmlFor="k-comment">
                Комментарий преподавателю <span className="font-normal text-muted-foreground">— необязательно</span>
              </FieldLabel>
              <Textarea id="k-comment" />
            </Field>
            <Field orientation="horizontal" className="rounded-[12px] bg-muted p-4">
              <FieldLabel htmlFor="k-pool" className="flex-col items-start gap-0">
                <span className="font-semibold">Показывать студентам открытый пул вопросов</span>
                <span className="font-normal text-muted-foreground">Студенты видят открытые вопросы вместе с заданием.</span>
              </FieldLabel>
              <Switch id="k-pool" defaultChecked />
            </Field>
          </FieldGroup>
        </SectionCard>

        <div className="grid grid-cols-[repeat(auto-fit,minmax(200px,1fr))] gap-4">
          {[
            { label: "Сдано", value: 18, total: 24, tone: "primary" as const },
            { label: "Ждут оценки", value: 12, total: 18, tone: "warning" as const },
            { label: "Оценено", value: 6, total: 18, tone: "success" as const },
          ].map((s) => (
            <div key={s.label} className="rounded-xl border border-border bg-card px-5 py-4">
              <div className="text-[13px] text-muted-foreground">{s.label}</div>
              <div className="mt-0.5 text-2xl font-bold">
                {s.value} <span className="text-sm font-normal text-muted-foreground">из {s.total}</span>
              </div>
              <Progress className="mt-3" tone={s.tone} value={(s.value / s.total) * 100} aria-label={s.label} />
            </div>
          ))}
        </div>

        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Студент</TableHead>
              <TableHead>Сдано</TableHead>
              <TableHead>Требования</TableHead>
              <TableHead>Оценка</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow>
              <TableCell className="font-semibold">Алексеев Дмитрий</TableCell>
              <TableCell className="text-muted-foreground">9 декабря</TableCell>
              <TableCell>
                <Badge variant="warning">5 из 6</Badge>
              </TableCell>
              <TableCell>
                <a href="#" className="font-medium no-underline">Оценить</a>
              </TableCell>
            </TableRow>
            <TableRow>
              <TableCell className="font-semibold">Борисова Мария</TableCell>
              <TableCell className="text-muted-foreground">8 декабря</TableCell>
              <TableCell>
                <Badge variant="success">6 из 6</Badge>
              </TableCell>
              <TableCell className="font-semibold">5</TableCell>
            </TableRow>
          </TableBody>
        </Table>

        <SectionCard className="pt-2">
          <Tabs defaultValue="pre">
            <TabsList aria-label="Вопросы">
              <TabsTrigger value="pre">Предварительные вопросы и ответы</TabsTrigger>
              <TabsTrigger value="own">Вопросы по работе студента</TabsTrigger>
            </TabsList>
            <TabsContent value="pre">
              <NumberedList>
                <NumberedListItem index={1}>Почему для обновления заметки выбран PUT, а не PATCH?</NumberedListItem>
                <NumberedListItem index={2}>Как устроены миграции и что произойдёт при откате последней?</NumberedListItem>
              </NumberedList>
            </TabsContent>
            <TabsContent value="own">Вопросы по работе</TabsContent>
          </Tabs>
        </SectionCard>

        <SectionCard title="Задание" aside="6 пунктов">
          <FileTile
            className="mt-4"
            name="lab3_metodichka.pdf"
            meta="Методичка · 14 страниц"
            action={
              <Button variant="outline">
                <DownloadIcon data-icon="inline-start" aria-hidden="true" />
                Скачать
              </Button>
            }
          />
          <Eyebrow className="mt-6">Открытые · 4</Eyebrow>
        </SectionCard>

        <EmptyState title="Ничего не найдено" description="Попробуйте другое название, группу или дисциплину." />
        <ErrorState error={new Error("x")} onRetry={noop} />
        <LoadingState />
        <ListSkeleton rows={3} />
        <BackButton href="/ui-kit" />
      </PageContainer>
    </div>
  );
}
