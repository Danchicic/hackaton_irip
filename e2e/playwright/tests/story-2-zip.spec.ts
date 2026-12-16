import path from "node:path";
import { expect, test } from "@playwright/test";
import { Api } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { storyClock } from "../support/run";
import { evidence, login } from "../support/ui";

const CRITERIA = [
  "POST /register с новым email возвращает HTTP 201",
  "Повторная регистрация с тем же email возвращает HTTP 409",
  "GET /users без авторизации возвращает HTTP 401",
];

type Check = { requirement_id: string; text: string; status: string | null };

async function uploadThroughForm(page: import("@playwright/test").Page, aid: string, zip: string) {
  await page.goto(`/student/assignments/${aid}/submit`);
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Выбрать файл" }).click();
  await (await chooser).setFiles(path.join(FIXTURES, "zips", zip));
  await expect(page.getByText(/· загружен$/)).toBeVisible();
  await page.getByRole("button", { name: "Отправить на проверку" }).click();
  await page.waitForURL(new RegExp(`/student/assignments/${aid}$`));
}

/**
 * Story 2: ZIP submission. An empty submit is refused in the form and creates no attempt; a real archive is
 * checked automatically; remarks exist only for criteria that actually failed; a project that does not build
 * is a deploy state with a next step, never a criterion failure; the student never receives hidden data.
 */
test("student submits a ZIP project and sees only what is meant for them", async ({ page }) => {
  const m = storiesRun();
  const clock = storyClock("story-2");
  const t = await Api.as(m.teacher);
  const aid = await t.publishedAssignment({ title: `ZIP ${m.run}`, discipline: m.discipline_main, criteria: CRITERIA });
  const s = await Api.as(m.students.s2);

  await login(page, m.students.s2);
  await page.goto(`/student/assignments/${aid}/submit`);
  await page.getByRole("button", { name: "Отправить на проверку" }).click();
  await expect(page.getByText("Выберите ZIP-архив проекта")).toBeVisible();
  await evidence(page, "story2-empty-submit");
  // The empty submit created nothing: no submission, no attempt, the work is still "not submitted".
  expect(await s.status(`/api/student/assignments/${aid}/submission`)).toBe(404);
  expect((await s.get(`/api/student/assignments/${aid}`)).status).toBe("not_submitted");
  expect(((await t.get(`/api/teacher/assignments/${aid}/submissions`)).items as { submission_id: string | null }[]).filter((r) => r.submission_id)).toHaveLength(0);

  await uploadThroughForm(page, aid, "users-api-no-auth.zip");
  const sub = await s.waitChecked(aid);
  clock.lap("no-auth checked");
  expect(sub.status).toBe("checked");
  expect(sub.attempts).toHaveLength(1);
  expect(sub.autocheck_notice ?? null).toBeNull();
  await page.reload();
  await expect(page.getByText("Автопроверка завершена")).toBeVisible();
  await evidence(page, "story2-student-checked");

  // The real end state of the check: 201 and 409 pass, 401 fails (the fixture returns the list without a token).
  const teacherView = await t.get(`/api/teacher/submissions/${await t.submissionId(aid, m.students.s2)}`);
  const status = (code: string) => (teacherView.requirements as Check[]).find((r) => r.text.includes(code))?.status;
  expect(status("201")).toBe("passed");
  expect(status("409")).toBe("passed");
  expect(status("401")).toBe("failed");

  // Automatic limited feedback: after signing in again the student sees the remark about authorization.
  await login(page, m.students.s2);
  await page.goto(`/student/assignments/${aid}`);
  const remarksCard = page.getByRole("region", { name: "Замечания преподавателя" });
  await expect(remarksCard).toContainText(/авториз|401/i);
  await expect(remarksCard).not.toContainText(/\b(201|409)\b/);
  await evidence(page, "story2-student-remark-after-relogin");

  // Remarks only for failed criteria; criteria the agent could not check get none.
  const failed = new Set((teacherView.requirements as Check[]).filter((r) => r.status === "failed").map((r) => r.requirement_id));
  const remarks = (await t.get(`/api/teacher/submissions/${teacherView.id}/feedback`)).items as { requirement_id: string | null }[];
  expect(remarks.length).toBeGreaterThan(0);
  for (const r of remarks) expect(failed.has(r.requirement_id ?? "")).toBe(true);

  // Nothing hidden reaches the student: neither in the response nor on the page.
  const raw = JSON.stringify(sub);
  for (const key of ["teacher_summary", "reference_answer", "evidence", "explanation", "hidden"]) expect(raw).not.toContain(key);
  const summary = teacherView.review?.teacher_summary as string | undefined;
  if (summary) await expect(page.getByText(summary.slice(0, 40))).toHaveCount(0);
  clock.lap("no-auth feedback checked");

  // A project that does not build: an understandable deploy state with the next step, no remarks, no failed criteria.
  const broken = await Api.as(m.students.s2f);
  await login(page, m.students.s2f);
  await uploadThroughForm(page, aid, "users-api-broken-build.zip");
  const failedDeploy = await broken.waitChecked(aid);
  clock.lap("broken build settled");
  expect(failedDeploy.status).toBe("deploy_failed");
  expect(failedDeploy.pipeline?.status).toBe("failed");
  expect(failedDeploy.pipeline?.can_rerun).toBe(true);
  expect(failedDeploy.feedback).toEqual([]);
  await page.reload();
  await expect(page.getByText(/Не развёрнуто: упал этап/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Запустить заново" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Замечания преподавателя" })).toHaveCount(0);
  await evidence(page, "story2-deploy-failed");
  const brokenView = await t.get(`/api/teacher/submissions/${await t.submissionId(aid, m.students.s2f)}`);
  for (const r of brokenView.requirements as Check[]) expect(r.status, `no false failure for «${r.text}»`).not.toBe("failed");
  expect((await t.get(`/api/teacher/submissions/${brokenView.id}/feedback`)).items).toEqual([]);
  clock.total();
});
