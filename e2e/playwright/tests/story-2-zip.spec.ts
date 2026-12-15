import path from "node:path";
import { expect, test } from "@playwright/test";
import { Api } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { evidence, login } from "../support/ui";

const CRITERIA = [
  "POST /register с новым email возвращает HTTP 201",
  "Повторная регистрация с тем же email возвращает HTTP 409",
  "GET /users без авторизации возвращает HTTP 401",
];

/**
 * Story 2: ZIP submission. An empty submit is refused in the form; a real archive is checked
 * automatically; remarks exist only for criteria that actually failed (not for launch problems);
 * the student never receives hidden data.
 */
test("student submits a ZIP project and sees only what is meant for them", async ({ page }) => {
  const m = storiesRun();
  const t = await Api.as(m.teacher);
  const aid = await t.publishedAssignment({ title: `ZIP ${m.run}`, discipline: m.discipline_main, criteria: CRITERIA });

  await login(page, m.students.s2);
  await page.goto(`/student/assignments/${aid}/submit`);
  await page.getByRole("button", { name: "Отправить на проверку" }).click();
  await expect(page.getByText("Выберите ZIP-архив проекта")).toBeVisible();
  await evidence(page, "story2-empty-submit");

  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Выбрать файл" }).click();
  await (await chooser).setFiles(path.join(FIXTURES, "zips", "users-api-no-auth.zip"));
  await expect(page.getByText(/· загружен$/)).toBeVisible();
  await page.getByRole("button", { name: "Отправить на проверку" }).click();
  await page.waitForURL(new RegExp(`/student/assignments/${aid}$`));

  const s = await Api.as(m.students.s2);
  const sub = await s.waitChecked(aid);
  await page.reload();
  await expect(page.getByText("Автопроверка завершена")).toBeVisible();
  await evidence(page, "story2-student-checked");

  // Automatic limited feedback: after signing in again the student sees the remark about authorization.
  await login(page, m.students.s2);
  await page.goto(`/student/assignments/${aid}`);
  const remarksCard = page.getByRole("region", { name: "Замечания преподавателя" });
  await expect(remarksCard).toContainText(/авториз|401/i);
  await evidence(page, "story2-student-remark-after-relogin");

  // Remarks only for failed criteria; criteria the agent could not check get none.
  const teacherView = await t.get(`/api/teacher/submissions/${await t.submissionId(aid)}`);
  const failed = new Set((teacherView.requirements as { requirement_id: string; status: string }[])
    .filter((r) => r.status === "failed").map((r) => r.requirement_id));
  const remarks = (await t.get(`/api/teacher/submissions/${teacherView.id}/feedback`)).items as { requirement_id: string | null }[];
  for (const r of remarks) expect(failed.has(r.requirement_id ?? "")).toBe(true);

  // Nothing hidden reaches the student: neither in the response nor on the page.
  const raw = JSON.stringify(sub);
  for (const key of ["teacher_summary", "reference_answer", "evidence", "explanation", "hidden"]) expect(raw).not.toContain(key);
  const summary = teacherView.review?.teacher_summary as string | undefined;
  if (summary) await expect(page.getByText(summary.slice(0, 40))).toHaveCount(0);
});
