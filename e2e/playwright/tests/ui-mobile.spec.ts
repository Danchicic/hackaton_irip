import path from "node:path";
import { type Locator, type Page, expect, test } from "@playwright/test";
import { Api, poll } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { evidence, expectNoHorizontalOverflow, loginForm, logout } from "../support/ui";

/**
 * Narrow screen (01-product.md, «Поведение интерфейса и API»; 03-verification.md, «Мобильный интерфейс»).
 * Runs in the `mobile-chrome` project: Chrome with iPhone 13 emulation (390×844, touch, mobile UA).
 * This is EMULATION, not a physical device; a phone check is a separate manual step (e2e/playwright/README.md).
 *
 * Path: login → choose assignment and submission → open a remark and the code lines → edit and publish one
 * question → save a grade → the student sees the result. Every screen is checked for sideways overflow; a
 * button covered by another element fails the click (Playwright actionability), so it counts as unreachable.
 *
 * Data: the reviewed «Feedback <run>» work of story 5 is reused when it exists (no extra model call);
 * otherwise it is prepared the same way as in story 5 (one real review).
 */
const CRITERIA = [
  "POST /register с новым email возвращает HTTP 201",
  "Повторная регистрация с тем же email возвращает HTTP 409",
  "GET /users без авторизации возвращает HTTP 401",
  "Ответы API не содержат пароль пользователя или его хеш (password_hash)",
];

async function reviewedWork(): Promise<{ aid: string; title: string; sid: string }> {
  const m = storiesRun();
  const t = await Api.as(m.teacher);
  const title = `Feedback ${m.run}`;
  const list = (await t.get("/api/teacher/assignments")).items as { id: string; title: string }[];
  let aid = list.find((a) => a.title === title)?.id;
  if (!aid) {
    aid = await t.publishedAssignment({ title, discipline: m.discipline_main, criteria: CRITERIA, feedbackMode: "manual" });
    const s = await Api.as(m.students.s5);
    await s.submitZip(aid, path.join(FIXTURES, "zips", "users-api-hash-leak.zip"));
    await s.waitChecked(aid);
  }
  const sid = await t.submissionId(aid, m.students.s5);
  await poll(async () => {
    const q = await t.get(`/api/teacher/submissions/${sid}/individual-questions`);
    const f = await t.get(`/api/teacher/submissions/${sid}/feedback`);
    return q.items.length > 0 && !q.generating && f.items.length > 0;
  }, 5 * 60_000);
  return { aid, title, sid };
}

async function tap(_page: Page, locator: Locator): Promise<void> {
  await locator.scrollIntoViewIfNeeded();
  await expect(locator).toBeInViewport();
  await locator.click();
}

test("narrow screen: teacher reviews, edits and publishes a question, grades; the student sees the result", async ({ page }) => {
  const m = storiesRun();
  const { aid, title, sid } = await reviewedWork();
  const t = await Api.as(m.teacher);
  const s = await Api.as(m.students.s5);
  const studentName = (await t.get(`/api/teacher/submissions/${sid}`)).student.full_name as string;

  await page.context().clearCookies();
  await page.goto("/login");
  await expectNoHorizontalOverflow(page);
  await loginForm(page, m.teacher);
  await expectNoHorizontalOverflow(page);

  // choose the assignment and the submission
  await tap(page, page.getByRole("link", { name: title, exact: true }).first());
  await page.waitForURL(new RegExp(`/teacher/assignments/${aid}$`));
  await expectNoHorizontalOverflow(page);
  await tap(page, page.getByRole("link", { name: studentName, exact: true }));
  await page.waitForURL(new RegExp(`/teacher/submissions/${sid}$`));
  await expectNoHorizontalOverflow(page);
  await evidence(page, "ui-mobile-submission");

  // a remark and the code lines behind it
  const tabs = page.getByRole("region", { name: "Вопросы и замечания" });
  await tap(page, tabs.getByRole("tab", { name: "Замечания студенту" }));
  const remark = tabs.getByRole("tabpanel").getByRole("listitem").first();
  await expect(remark).toContainText(/Требование \d+/);
  const codeLink = page.getByTitle("Открыть в коде проверенной версии").first();
  await tap(page, codeLink);
  const sheet = page.getByRole("dialog");
  await expect(sheet.getByText(/строк[аи] \d+/).first()).toBeVisible();
  await expect(sheet.locator("[data-marked=true]").first()).toBeVisible();
  // Measured after the slide-in animation (it starts 40 px to the right); during it the box is still moving.
  await expect
    .poll(async () => {
      const box = await sheet.boundingBox();
      return Boolean(box && box.x >= 0 && box.x + box.width <= 391);
    }, { message: "the code sheet fits the screen", timeout: 5_000 })
    .toBe(true);
  await evidence(page, "ui-mobile-code");
  await page.keyboard.press("Escape");
  await expect(sheet).toBeHidden();

  // edit one question; switching tabs on the way does not lose the edit
  await tap(page, tabs.getByRole("tab", { name: "Вопросы по работе студента" }));
  await tap(page, tabs.getByRole("button", { name: "Изменить вопрос 1" }));
  const text = tabs.getByRole("textbox", { name: "Текст вопроса" });
  const edited = `${(await text.inputValue()).replace(/[?\s]+$/, "").replace(/ \(мобильная правка\)$/, "")} (мобильная правка)?`;
  await text.fill(edited);
  await tap(page, tabs.getByRole("tab", { name: "Замечания студенту" }));
  await tap(page, tabs.getByRole("tab", { name: "Вопросы по работе студента" }));
  await expect(text).toHaveValue(edited);
  await tap(page, tabs.getByRole("button", { name: "Сохранить" }));
  await expect(tabs.getByText(edited)).toBeVisible();
  const publish = tabs.getByRole("button", { name: "Опубликовать вопрос 1 студенту" });
  if (await publish.isVisible()) await tap(page, publish);
  await expect(tabs.getByRole("button", { name: "Скрыть вопрос 1 от студента" })).toBeVisible();
  await expectNoHorizontalOverflow(page);
  await evidence(page, "ui-mobile-question");

  // save a grade
  const grades = page.getByRole("group", { name: "Оценка" });
  await tap(page, grades.getByRole("button", { name: "5" }));
  const comment = page.getByRole("textbox", { name: "Комментарий студенту" });
  await comment.fill("Проверено с телефона");
  await tap(page, page.getByRole("button", { name: "Сохранить оценку" }));
  await expect(page.getByText(/^Сохранено /)).toBeVisible();
  expect((await t.get(`/api/teacher/submissions/${sid}`)).grade).toMatchObject({ value: 5, comment: "Проверено с телефона" });
  await page.reload();
  await expect(grades.getByRole("button", { name: "5" })).toHaveAttribute("aria-pressed", "true");
  await expect(comment).toHaveValue("Проверено с телефона");
  await evidence(page, "ui-mobile-grade");

  // the student sees the result
  await logout(page);
  await loginForm(page, m.students.s5);
  await tap(page, page.getByRole("link", { name: new RegExp(m.discipline_main) }).first());
  await tap(page, page.getByRole("link", { name: title, exact: true }).first());
  await page.waitForURL(new RegExp(`/student/assignments/${aid}$`));
  await expect(page.getByLabel("Оценка 5")).toBeVisible();
  await expect(page.getByText("Проверено с телефона")).toBeVisible();
  await tap(page, page.getByRole("tab", { name: "Вопросы по моей работе" }));
  await expect(page.getByText(edited)).toBeVisible();
  await expectNoHorizontalOverflow(page);
  await evidence(page, "ui-mobile-student");

  const own = await s.get(`/api/student/assignments/${aid}/submission`);
  expect(own.grade).toMatchObject({ value: 5, comment: "Проверено с телефона" });
  expect((own.individual_questions as { text: string }[]).map((q) => q.text)).toContain(edited);
  const raw = JSON.stringify(own);
  for (const key of ["reference_answer", "teacher_summary", "basis"]) expect(raw).not.toContain(key);
});
