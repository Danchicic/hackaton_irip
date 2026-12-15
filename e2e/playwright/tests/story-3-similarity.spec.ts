import path from "node:path";
import { expect, test } from "@playwright/test";
import { Api } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { evidence, login } from "../support/ui";

/**
 * Story 3: similarity of three submissions with the teacher's template excluded. A renamed copy is
 * still found, fragments show file and lines on both sides, and the wording accuses no one.
 */
test("similarity finds a renamed copy and shows fragments without accusing", async ({ page }) => {
  const m = storiesRun();
  const zips = path.join(FIXTURES, "zips");
  const t = await Api.as(m.teacher);
  const aid = await t.publishedAssignment({
    title: `Similarity ${m.run}`,
    discipline: m.discipline_main,
    criteria: ["Программа печатает сумму переданных чисел"],
    template: path.join(zips, "similarity-template.zip"),
  });
  const students: Api[] = [];
  for (const [key, zip] of [["s3a", "a"], ["s3b", "b"], ["s3c", "c"]] as const) {
    const s = await Api.as(m.students[key]);
    await s.submitZip(aid, path.join(zips, `similarity-sub-${zip}.zip`));
    students.push(s);
  }
  for (const s of students) await s.waitChecked(aid);

  await login(page, m.teacher);
  await page.goto(`/teacher/assignments/${aid}`);
  const panel = page.getByRole("region", { name: "Сходство работ" }).or(page.locator("section", { hasText: "Сходство работ" })).first();
  await panel.getByRole("button", { name: "Запустить сравнение" }).click();
  await expect(panel.getByText("Код из шаблона преподавателя исключён из сравнения.")).toBeVisible({ timeout: 10 * 60_000 });
  await expect(panel.getByText("Совпадение — повод обсудить решение на защите, а не вывод о списывании.")).toBeVisible();
  const high = panel.getByText(/\d+ % · Высокое/).first();
  await expect(high).toBeVisible({ timeout: 10 * 60_000 });
  await expect(panel).not.toContainText(/списал|плагиат|нарушени/i);

  await panel.getByRole("button", { name: /Сравнить фрагменты: Студент S3A .* и Студент S3B|Сравнить фрагменты: Студент S3B .* и Студент S3A/ }).click();
  const sheet = page.getByRole("dialog");
  await expect(sheet.getByText(/solution\.py/).first()).toBeVisible();
  await expect(sheet.getByText(/строки \d+[–-]\d+/).first()).toBeVisible();
  await expect(sheet.getByText(/строки \d+[–-]\d+/)).toHaveCount(2);
  await evidence(page, "story3-fragments");

  // The unrelated solution was compared too, but forms no similar pair.
  await page.keyboard.press("Escape");
  const result = await t.get(`/api/teacher/assignments/${aid}/similarity`);
  expect(result.template_excluded).toBe(true);
  expect(result.compared).toBe(3);
  await expect(panel.getByRole("listitem")).toHaveCount(1);
  await expect(panel).not.toContainText("S3C");
  const student = await Api.as(m.students.s3a);
  const raw = JSON.stringify(await student.get(`/api/student/assignments/${aid}/submission`));
  expect(raw).not.toMatch(/"percent"|"pairs"|"fragments"|"template_excluded"|S3B/);
});
