import path from "node:path";
import { type Page, expect, test } from "@playwright/test";
import { Api } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { evidence, login, loginForm, logout } from "../support/ui";

/**
 * Server-side access (01-product.md, «Поведение интерфейса и API»; 03-verification.md, «Прямой доступ»):
 * a copied teacher URL, another student's work and a closed source file give a student nothing and change
 * nothing — in the UI, in the API answers and after the back button. After a role switch the previous
 * user's private data disappears from the interface, also in another tab of the same browser.
 *
 * The archive has no compose file: deployment fails fast, no review and no model call.
 */
const ZIP = path.join(FIXTURES, "zips", "ui-no-compose.zip");
const CRITERIA = ["Проект собирается и запускается одной командой"];

async function prepare() {
  const m = storiesRun();
  const secret = `Эталон-${m.run}-${Date.now()}`;
  const t = await Api.as(m.teacher);
  const aid = await t.publishedAssignment({
    title: `UI access ${m.run}`,
    discipline: m.discipline_main,
    criteria: CRITERIA,
    questions: [{ kind: "open", text: "Как запускается проект?", reference_answer: secret }],
  });
  const author = await Api.as(m.students.s4a);
  await author.submitZip(aid, ZIP);
  await author.waitChecked(aid, 5 * 60_000);
  const sid = await t.submissionId(aid);
  return { m, t, aid, sid, secret, url: `/teacher/submissions/${sid}` };
}

/** Collects every API answer the page receives that carries the secret (must stay empty for a student). */
function leakWatch(page: Page, secret: string): string[] {
  const leaks: string[] = [];
  page.on("response", async (res) => {
    if (!res.url().includes("/api/")) return;
    const body = await res.text().catch(() => "");
    if (body.includes(secret)) leaks.push(`${res.status()} ${res.url()}`);
  });
  return leaks;
}

async function expectNoTeacherData(page: Page, secret: string): Promise<void> {
  // let a late render or redirect happen before checking
  await page.waitForLoadState("networkidle");
  await expect(page.getByText(secret)).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Сохранить оценку" })).toHaveCount(0);
  await expect(page.getByText("Предварительные вопросы и ответы")).toHaveCount(0);
}

test("student: copied teacher URL, foreign work and closed files give no data and change nothing, also after Back", async ({ page }) => {
  const { m, t, aid, sid, secret, url } = await prepare();

  await login(page, m.teacher);
  await page.goto(url);
  await expect(page.getByText(secret)).toBeVisible();
  const teacherUrl = page.url();

  // Role switch in the same browser tab: a classmate who did not submit and the author.
  await logout(page);
  const leaks = leakWatch(page, secret);
  for (const student of [m.students.s4b, m.students.s4a]) {
    await loginForm(page, student);
    await expect(page).toHaveURL(/\/student$/);
    await expectNoTeacherData(page, secret);

    await page.goto(teacherUrl); // the copied address of the teacher screen
    await expect(page).toHaveURL(/\/student$/);
    await expectNoTeacherData(page, secret);

    // the back button walks through the earlier screens, including the teacher's one
    for (let step = 0; step < 6; step++) {
      if (!(await page.goBack().catch(() => null))) break;
      await expectNoTeacherData(page, secret);
    }
    await page.goto("/student");
    await logout(page);
  }
  expect(leaks, "no API answer to a student may carry the reference answer").toEqual([]);

  // The same through the API with each student's own session.
  const before = await t.get(`/api/teacher/submissions/${sid}`);
  for (const student of [m.students.s4b, m.students.s4a]) {
    const api = await Api.as(student);
    const reads = [
      `/api/teacher/submissions/${sid}`,
      `/api/teacher/submissions/${sid}/questions`,
      `/api/teacher/submissions/${sid}/feedback`,
      `/api/teacher/submissions/${sid}/source/tree`,
      `/api/teacher/submissions/${sid}/source/file?path=ui-lab/main.py`,
      `/api/teacher/assignments/${aid}/submissions`,
    ];
    for (const read of reads) {
      const res = await api.raw("GET", read);
      expect([403, 404], read).toContain(res.status());
      expect(await res.text()).not.toContain(secret);
    }
    const writes: [string, string, unknown][] = [
      ["PUT", `/api/teacher/submissions/${sid}/grade`, { value: 5, comment: "сам себе" }],
      ["POST", `/api/teacher/submissions/${sid}/individual-questions/visibility`, { visible: true }],
      ["POST", `/api/teacher/submissions/${sid}/review/rerun`, undefined],
    ];
    for (const [method, write, body] of writes) {
      const res = await api.raw(method as "PUT" | "POST", write, body);
      expect([403, 404], write).toContain(res.status());
    }
  }
  // the classmate has no submission: their own endpoint does not open the author's one
  expect((await (await Api.as(m.students.s4b)).raw("GET", `/api/student/assignments/${aid}/submission`)).status()).toBe(404);
  const after = await t.get(`/api/teacher/submissions/${sid}`);
  expect(after.grade).toEqual(before.grade);
  expect(after.attempt).toEqual(before.attempt);

  // Another teacher with the copied link sees an error, not the work.
  await loginForm(page, m.teacher2);
  await page.goto(teacherUrl);
  await expect(page.getByText("Не удалось загрузить работу студента")).toBeVisible();
  await expectNoTeacherData(page, secret);
  await evidence(page, "ui-access-teacher2");
});

test("role switch in another tab removes the previous user's screen and data", async ({ page, context }) => {
  const { m, secret, url } = await prepare();

  await login(page, m.teacher);
  await page.goto(url);
  await expect(page.getByText(secret)).toBeVisible();

  // Second tab of the same browser: logout and login as the student (the refresh cookie is shared).
  const other = await context.newPage();
  await other.goto("/teacher");
  await logout(other);
  await loginForm(other, m.students.s4a);

  // The first tab must not keep showing the teacher's screen until the old access token expires.
  await expect(page).not.toHaveURL(/\/teacher\//, { timeout: 15_000 });
  await expectNoTeacherData(page, secret);
  await evidence(page, "ui-access-other-tab");
  await other.close();
});
