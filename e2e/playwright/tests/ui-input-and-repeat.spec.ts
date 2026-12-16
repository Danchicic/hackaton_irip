import path from "node:path";
import { type Page, expect, test } from "@playwright/test";
import { Api } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { evidence, login, loginForm, logout } from "../support/ui";

/**
 * Wrong input and repeated actions (docs/specs/irip-final/01-product.md, «Поведение интерфейса и API»;
 * 03-verification.md, «Проверки интерфейса и прав»: «Ошибка и исправление», «Повтор действия»).
 *
 * Preconditions come from the API; the user actions go through the UI; every result is compared with the
 * stored state read back from the API. The project archive has no compose file: deployment fails in seconds
 * and no review (no model call) is started — these checks are about attempts, grades and forms.
 */
const ZIP = path.join(FIXTURES, "zips", "ui-no-compose.zip");
const CRITERIA = ["Проект собирается и запускается одной командой"];
const COMMENT = "Хорошая структура. На защите покажите, как запускается проект.";

type Attempt = { number: number; status: string };
type Sub = { attempt: { number: number; submitted_at: string }; attempts: Attempt[]; grade: { value: number; comment: string | null } | null };

const submitButton = (page: Page) => page.getByRole("button", { name: "Отправить на проверку" });

async function chooseZip(page: Page): Promise<void> {
  await page.getByLabel("ZIP-архив проекта").setInputFiles(ZIP);
  await expect(page.getByText(/· загружен/)).toBeVisible();
}

test("submission: lost response and double click make one attempt each, a resubmission is a separate attempt", async ({ page }) => {
  const m = storiesRun();
  const t = await Api.as(m.teacher);
  const aid = await t.publishedAssignment({ title: `UI repeat ${m.run}`, discipline: m.discipline_main, criteria: CRITERIA });
  const s = await Api.as(m.students.s2);

  await login(page, m.students.s2);
  await page.goto(`/student/assignments/${aid}/submit`);
  await chooseZip(page);

  // The server gets the first request and creates the attempt; the answer never reaches the browser.
  let lost = 0;
  await page.route("**/api/student/assignments/*/submissions", async (route) => {
    if (lost++ > 0) return route.continue();
    await route.fetch();
    await route.abort("connectionreset");
  });
  await submitButton(page).click();
  await expect(page.getByRole("alert").filter({ hasText: /сет|соединени|связ|Network/i })).toBeVisible();
  await expect(submitButton(page)).toBeEnabled();
  // The user repeats the same operation.
  await submitButton(page).click();
  await page.waitForURL(new RegExp(`/student/assignments/${aid}$`));
  await page.unrouteAll({ behavior: "ignoreErrors" });

  let sub = await s.get<Sub>(`/api/student/assignments/${aid}/submission`);
  expect(sub.attempts.map((a) => a.number), "retry after a lost response must not create a hidden attempt").toEqual([1]);

  // A deliberate resubmission, sent with a fast double click: exactly one more attempt.
  await page.getByRole("link", { name: "Загрузить заново" }).click();
  await page.waitForURL(/\/submit$/);
  await chooseZip(page);
  await submitButton(page).dblclick();
  await page.waitForURL(new RegExp(`/student/assignments/${aid}$`));
  sub = await s.get<Sub>(`/api/student/assignments/${aid}/submission`);
  expect(sub.attempts.map((a) => a.number).sort()).toEqual([1, 2]);
  expect(sub.attempt.number).toBe(2);

  // The student sees both attempts and which one is current.
  const history = page.getByRole("list", { name: "История попыток" });
  await expect(history.getByRole("listitem")).toHaveCount(2);
  await expect(history.getByRole("listitem").filter({ hasText: "Попытка 2" })).toContainText("текущая");
  await evidence(page, "ui-repeat-student-attempts");

  // The teacher's list and card agree on the current attempt.
  const sid = await t.submissionId(aid);
  const detail = await t.get(`/api/teacher/submissions/${sid}`);
  const row = ((await t.get(`/api/teacher/assignments/${aid}/submissions`)).items as { submission_id: string; submitted_at: string }[]).find(
    (r) => r.submission_id === sid,
  )!;
  expect(detail.attempt.number).toBe(2);
  expect(detail.attempts_count).toBe(2);
  expect(row.submitted_at).toBe(detail.attempt.submitted_at);
  expect(detail.attempt.submitted_at).toBe(sub.attempt.submitted_at);

  await logout(page);
  await loginForm(page, m.teacher);
  await page.goto(`/teacher/submissions/${sid}`);
  await expect(page.getByText(/попытка 2/)).toBeVisible();
  await evidence(page, "ui-repeat-teacher-card");
});

test("grade: a comment without a grade shows what to fix, then saves on the same page and survives reload and re-login", async ({ page }) => {
  const m = storiesRun();
  const t = await Api.as(m.teacher);
  const aid = await t.publishedAssignment({ title: `UI grade ${m.run}`, discipline: m.discipline_main, criteria: CRITERIA });
  const s = await Api.as(m.students.s3c);
  await s.submitZip(aid, ZIP);
  await s.waitChecked(aid, 5 * 60_000);
  const sid = await t.submissionId(aid);
  const url = `/teacher/submissions/${sid}`;

  await login(page, m.teacher);
  await page.goto(url);
  const comment = page.getByRole("textbox", { name: "Комментарий студенту" });
  const save = page.getByRole("button", { name: "Сохранить оценку" });
  const grades = page.getByRole("group", { name: "Оценка" });
  await comment.fill(COMMENT);
  await save.click();

  await expect(page.getByText("Выберите оценку")).toBeVisible();
  await expect(comment).toHaveValue(COMMENT);
  await expect(page).toHaveURL(new RegExp(`${url}$`));
  expect((await t.get(`/api/teacher/submissions/${sid}`)).grade, "a rejected save must not store anything").toBeNull();
  await evidence(page, "ui-grade-missing-value");

  await grades.getByRole("button", { name: "4" }).click();
  await expect(page.getByText("Выберите оценку")).toBeHidden();
  await save.dblclick(); // a fast double click saves once
  await expect(page.getByText(/^Сохранено /)).toBeVisible();

  const stored = await t.get(`/api/teacher/submissions/${sid}`);
  expect(stored.grade).toMatchObject({ value: 4, comment: COMMENT });

  const expectGradeOnCard = async () => {
    await expect(grades.getByRole("button", { name: "4" })).toHaveAttribute("aria-pressed", "true");
    await expect(comment).toHaveValue(COMMENT);
  };
  await page.reload();
  await expectGradeOnCard();

  // The list shows the same grade as the card.
  await page.goto(`/teacher/assignments/${aid}`);
  const rowName = (await t.get(`/api/teacher/submissions/${sid}`)).student.full_name as string;
  const row = page.getByRole("row").filter({ has: page.getByRole("rowheader", { name: rowName }) });
  await expect(row.getByRole("cell").last()).toHaveText("4");

  await logout(page);
  await loginForm(page, m.teacher);
  await page.goto(url);
  await expectGradeOnCard();

  await logout(page);
  await loginForm(page, m.students.s3c);
  await page.goto(`/student/assignments/${aid}`);
  await expect(page.getByLabel("Оценка 4")).toBeVisible();
  await expect(page.getByText(COMMENT)).toBeVisible();
  const own = await s.get<Sub>(`/api/student/assignments/${aid}/submission`);
  expect(own.grade).toMatchObject({ value: 4, comment: COMMENT });
  await page.reload();
  await expect(page.getByLabel("Оценка 4")).toBeVisible();
  await evidence(page, "ui-grade-student");
});
