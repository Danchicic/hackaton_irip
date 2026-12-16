import path from "node:path";
import { expect, test } from "@playwright/test";
import { Api } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { storyClock } from "../support/run";
import { evidence, login } from "../support/ui";

/**
 * Story 3: similarity of three submissions with the teacher's template excluded. A renamed copy is
 * still found, fragments show file and lines on both sides, and the wording accuses no one.
 */
test("similarity finds a renamed copy and shows fragments without accusing", async ({ page }) => {
  const m = storiesRun();
  const clock = storyClock("story-3");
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
  clock.lap("three submissions checked");
  // What the comparison must not change: the students' state, rights and (absent) grades.
  const snapshot = async () =>
    Promise.all(
      students.map(async (s) => {
        const sub = await s.get(`/api/student/assignments/${aid}/submission`);
        return { status: sub.status, grade: sub.grade, can_resubmit: sub.can_resubmit, attempts: sub.attempts.length };
      }),
    );
  const before = await snapshot();
  const sids = {
    s3a: await t.submissionId(aid, m.students.s3a),
    s3b: await t.submissionId(aid, m.students.s3b),
    s3c: await t.submissionId(aid, m.students.s3c),
  };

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
  type Side = { submission_id: string };
  type Pair = { a: Side; b: Side; level: string; fragments: { a: { path: string; start: number; end: number }; b: { path: string } }[] };
  const pairs = result.pairs as Pair[];
  const paired = (p: Pair) => [p.a.submission_id, p.b.submission_id].sort().join();
  expect(pairs.filter((p) => p.level !== "low").map(paired)).toEqual([[sids.s3a, sids.s3b].sort().join()]);
  for (const p of pairs.filter((x) => x.level !== "low")) {
    expect([p.a.submission_id, p.b.submission_id]).not.toContain(sids.s3c);
    // Only the students' own code matched, the template lines (1–4 of solution.py, main.py, README) did not.
    for (const f of p.fragments) {
      expect(f.a.path).toBe("solution.py");
      expect(f.a.end).toBeGreaterThan(4);
    }
  }
  // Rights and grades are unchanged by the comparison; nobody got a grade or lost the right to resubmit.
  expect(await snapshot()).toEqual(before);
  for (const sid of Object.values(sids)) expect((await t.get(`/api/teacher/submissions/${sid}`)).grade).toBeNull();
  clock.lap("similarity checked");
  const student = await Api.as(m.students.s3a);
  const raw = JSON.stringify(await student.get(`/api/student/assignments/${aid}/submission`));
  expect(raw).not.toMatch(/"percent"|"pairs"|"fragments"|"template_excluded"|S3B/);
  expect(await student.status(`/api/teacher/assignments/${aid}/similarity`)).toBe(403);
  clock.total();
});
