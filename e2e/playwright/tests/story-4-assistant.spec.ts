import path from "node:path";
import { expect, test } from "@playwright/test";
import { Api, poll } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { askAgent, evidence, login } from "../support/ui";

const CRITERIA = [
  "POST /register с новым email возвращает HTTP 201",
  "Повторная регистрация с тем же email возвращает HTTP 409",
  "GET /users без авторизации возвращает HTTP 401",
];

/**
 * Story 4: the teacher asks AssistantAgent to check registration (201/409) on a running submission,
 * gets logs and handler code as facts, saves the check as a scenario, approves it, and the scenario
 * is applied to a new submission.
 */
test("assistant checks registration, the check becomes an approved scenario", async ({ page }) => {
  const m = storiesRun();
  const zip = path.join(FIXTURES, "zips", "users-api-hash-leak.zip");
  const t = await Api.as(m.teacher);
  const aid = await t.publishedAssignment({ title: `Assistant ${m.run}`, discipline: m.discipline_main, criteria: CRITERIA });
  const first = await Api.as(m.students.s4a);
  await first.submitZip(aid, zip);
  await first.waitChecked(aid);
  const sid = await t.submissionId(aid, m.students.s4a);

  await login(page, m.teacher);
  await page.goto(`/teacher/submissions/${sid}`);
  const reply = await askAgent(
    page,
    "Проверь регистрацию: новый email должен давать 201, повтор того же email — 409. Покажи журнал приложения и код обработчика регистрации.",
  );
  await expect(reply).toContainText("201");
  await expect(reply).toContainText("409");
  await expect(reply.getByText("HTTP", { exact: true }).or(reply.getByText("Журнал", { exact: true })).first()).toBeVisible();
  await expect(reply.getByText("Файл", { exact: true }).first()).toBeVisible();
  await evidence(page, "story4-assistant-reply");

  const scenarios = () => t.get(`/api/teacher/assignments/${aid}/scenarios`).then((r) => r.items as { id: string; title: string; status: string }[]);
  const before = (await scenarios()).length;
  await askAgent(page, "Сохрани эту проверку повторной регистрации как сценарий для задания.");
  const drafted = await poll(async () => {
    const items = await scenarios();
    return items.length > before ? items[items.length - 1] : undefined;
  }, 5 * 60_000);
  expect(drafted.status).toBe("draft");

  await page.goto(`/teacher/assignments/${aid}`);
  const checks = page.getByRole("region", { name: "Сохранённые проверки" });
  await checks.getByRole("button", { name: `Утвердить проверку «${drafted.title}»` }).click();
  await expect(checks.getByText("Утверждена").first()).toBeVisible();
  await evidence(page, "story4-scenario-approved");

  // A new submission gets the approved scenario; the student does not see it.
  const second = await Api.as(m.students.s4b);
  await second.submitZip(aid, zip);
  const studentView = await second.waitChecked(aid);
  expect(JSON.stringify(studentView)).not.toContain(drafted.title);
  const sid2 = await t.submissionId(aid, m.students.s4b);
  await page.goto(`/teacher/submissions/${sid2}`);
  const applied = page.getByRole("region", { name: "Сохранённые проверки" });
  await expect(applied.getByText(drafted.title)).toBeVisible();
  await evidence(page, "story4-scenario-applied");
});
