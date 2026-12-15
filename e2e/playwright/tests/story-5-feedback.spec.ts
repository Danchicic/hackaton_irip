import path from "node:path";
import { expect, test } from "@playwright/test";
import { Api, poll } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { evidence, login } from "../support/ui";

const CRITERIA = [
  "POST /register с новым email возвращает HTTP 201",
  "Повторная регистрация с тем же email возвращает HTTP 409",
  "GET /users без авторизации возвращает HTTP 401",
  "Ответы API не содержат пароль пользователя или его хеш (password_hash)",
];

/**
 * Story 5: analysis against approved criteria in manual feedback mode. The password_hash leak is a
 * separate failed criterion next to passed 201/409/401; a remark leads to its criterion and to file
 * and lines; the teacher edits one question and publishes only it.
 */
test("manual feedback: leak shown separately, remark → criterion → code, one question published", async ({ page }) => {
  const m = storiesRun();
  const t = await Api.as(m.teacher);
  const aid = await t.publishedAssignment({
    title: `Feedback ${m.run}`,
    discipline: m.discipline_main,
    criteria: CRITERIA,
    feedbackMode: "manual",
  });
  const s = await Api.as(m.students.s5);
  await s.submitZip(aid, path.join(FIXTURES, "zips", "users-api-hash-leak.zip"));
  const before = await s.waitChecked(aid);
  expect(before.feedback ?? []).toHaveLength(0); // manual mode: nothing published yet
  const sid = await t.submissionId(aid, m.students.s5);
  await poll(async () => {
    const q = await t.get(`/api/teacher/submissions/${sid}/individual-questions`);
    return q.items.length > 0 && !q.generating;
  }, 5 * 60_000);

  await login(page, m.teacher);
  await page.goto(`/teacher/submissions/${sid}`);
  const reqs = page.getByRole("region", { name: "Прохождение требований" }).or(page.locator("section", { hasText: "Прохождение требований" })).first();
  const leak = reqs.getByRole("listitem").filter({ hasText: "password_hash" }).first();
  await expect(leak.getByLabel("Не пройдено")).toBeVisible();
  for (const code of ["201", "409", "401"]) {
    await expect(reqs.getByRole("listitem").filter({ hasText: `HTTP ${code}` }).first().getByLabel("Пройдено")).toBeVisible();
  }
  await evidence(page, "story5-requirements");

  const tabs = page.getByRole("region", { name: "Вопросы и замечания" });
  await tabs.getByRole("tab", { name: "Замечания студенту" }).click();
  const remark = tabs.getByRole("tabpanel").getByRole("listitem").first();
  await expect(remark).toContainText(/Требование \d+: .*password_hash/);
  await expect(remark.getByText("Где в коде")).toBeVisible();
  await remark.getByTitle("Открыть в коде проверенной версии").first().click();
  await expect(page.getByRole("dialog").getByText(/строк[аи] \d+/).first()).toBeVisible();
  await evidence(page, "story5-remark-code");
  await page.keyboard.press("Escape");

  await tabs.getByRole("tab", { name: "Вопросы по работе студента" }).click();
  await tabs.getByRole("button", { name: "Изменить вопрос 1" }).click();
  const text = tabs.getByRole("textbox", { name: "Текст вопроса" });
  const edited = `${(await text.inputValue()).replace(/[?\s]+$/, "")} — покажите это место в коде?`;
  await text.fill(edited);
  await tabs.getByRole("button", { name: "Сохранить" }).click();
  await tabs.getByRole("button", { name: "Опубликовать вопрос 1 студенту" }).click();
  await expect(tabs.getByRole("button", { name: "Скрыть вопрос 1 от студента" })).toBeVisible();
  await evidence(page, "story5-question-published");

  const after = await s.get(`/api/student/assignments/${aid}/submission`);
  expect((after.individual_questions as { text: string }[]).map((q) => q.text)).toEqual([edited]);
  expect(after.feedback ?? []).toHaveLength(0);
  const raw = JSON.stringify(after);
  for (const key of ["reference_answer", "teacher_summary", "evidence", "explanation"]) expect(raw).not.toContain(key);

  await login(page, m.students.s5);
  await page.goto(`/student/assignments/${aid}`);
  await page.getByRole("tab", { name: "Вопросы по моей работе" }).click();
  await expect(page.getByText(edited)).toBeVisible();
  await evidence(page, "story5-student-view");
});
