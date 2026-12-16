import { execFileSync } from "node:child_process";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { Api, poll } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { emailFingerprint, removeAttemptSandbox, storyClock } from "../support/run";
import { askAgent, evidence, login } from "../support/ui";

const CRITERIA = [
  "POST /register с новым email возвращает HTTP 201",
  "Повторная регистрация с тем же email возвращает HTTP 409",
  "GET /users без авторизации возвращает HTTP 401",
];
const zip = (name: string) => path.join(FIXTURES, "zips", `${name}.zip`);

type Step = { node: string | null; tool: string | null; status: string; summary: string | null };
type Evidence = { id: string; kind: string; ref: string; excerpt: string | null };
type ChatMessage = { role: string; text: string; run_status: string | null; steps: Step[]; evidence: Evidence[] };
type ScenarioCheck = { scenario_id: string | null; title: string; status: string; explanation: string | null; evidence: { kind?: string; ref?: string }[] };
type Scenario = { id: string; title: string; steps: string[]; expected: string; status: string };

const runningSandboxes = (attemptId: string) =>
  execFileSync("docker", ["ps", "-q", "--filter", `label=skillproof.attempt=${attemptId}`], { encoding: "utf-8" }).split("\n").filter(Boolean).length;

async function lastAssistant(t: Api, sid: string): Promise<ChatMessage> {
  const history = (await t.get(`/api/teacher/submissions/${sid}/chat/messages`)) as { items: ChatMessage[] };
  const replies = history.items.filter((m) => m.role === "assistant");
  expect(replies.length).toBeGreaterThan(0);
  return replies[replies.length - 1];
}

async function scenarioResult(t: Api, aid: string, login_: string): Promise<{ sid: string; scenarios: ScenarioCheck[]; requirements: { text: string; status: string | null }[] }> {
  const sid = await t.submissionId(aid, login_);
  const view = await t.get(`/api/teacher/submissions/${sid}`);
  return { sid, scenarios: view.scenarios as ScenarioCheck[], requirements: view.requirements };
}

async function openScenarioResult(page: Page, sid: string, title: string, label: "Пройдено" | "Не пройдено") {
  await page.goto(`/teacher/submissions/${sid}`);
  const applied = page.getByRole("region", { name: "Сохранённые проверки" });
  const item = applied.getByRole("listitem").filter({ hasText: title });
  await expect(item).toHaveCount(1);
  await expect(item.getByLabel(label)).toBeVisible();
}

/**
 * Story 4. The environment of the selected attempt is stopped, so AssistantAgent itself has to launch that
 * attempt's version (tool app_deploy) before it registers one fresh e-mail twice: 201, then 409 for the same
 * address. The reply carries the real responses, the log, the requirement and a working link to the handler.
 * The check is saved as a draft scenario, is not applied before approval, and after approval it runs on new
 * submissions: `passed` with evidence on a correct solution, `failed` on the control (repeat → 201).
 */
test("assistant launches the work, checks registration, the check becomes an approved scenario", async ({ page }) => {
  const m = storiesRun();
  const clock = storyClock("story-4");
  const t = await Api.as(m.teacher);
  const aid = await t.publishedAssignment({ title: `Assistant ${m.run}`, discipline: m.discipline_main, criteria: CRITERIA });
  const first = await Api.as(m.students.s4a);
  await first.submitZip(aid, zip("users-api-correct"));
  await first.waitChecked(aid);
  clock.lap("first submission checked");
  const sid = await t.submissionId(aid, m.students.s4a);
  const detail = await t.get(`/api/teacher/submissions/${sid}`);
  const attemptId = detail.attempt.id as string;
  const archiveSha = detail.attempt.archive?.sha256 as string | undefined;

  // Precondition: the environment of the selected attempt is gone (as after its TTL), the agent must launch it.
  removeAttemptSandbox(attemptId);
  expect(runningSandboxes(attemptId)).toBe(0);

  const email = `e2e-${m.run}-${Date.now()}@example.test`.toLowerCase();
  const fp = emailFingerprint(email);
  await login(page, m.teacher);
  await page.goto(`/teacher/submissions/${sid}`);
  const reply = await askAgent(
    page,
    `Запусти выбранную работу и проверь регистрацию: зарегистрируй ${email} с паролем Secret-pass-1 (ожидается 201), ` +
      "затем повтори тот же запрос с тем же email (ожидается 409). Покажи журнал приложения, пункт задания и код обработчика регистрации.",
  );
  clock.lap("assistant replied");
  await evidence(page, "story4-assistant-reply");

  // The facts of the run, read back from the chat history.
  const msg = await lastAssistant(t, sid);
  expect(msg.run_status).toBe("completed");
  const tools = msg.steps.map((s) => s.tool).filter((x): x is string => !!x);
  const deployAt = tools.indexOf("app_deploy");
  const httpAt = tools.indexOf("app_http_request");
  expect(deployAt, "the agent launched the work itself").toBeGreaterThanOrEqual(0);
  expect(httpAt).toBeGreaterThan(deployAt);
  // Only the selected attempt's environment runs (the gateway takes the attempt from the chat token).
  expect(runningSandboxes(attemptId)).toBe(1);

  const launch = msg.evidence.find((e) => e.kind === "log" && e.ref.startsWith("запуск попытки"));
  expect(launch, "launch evidence").toBeTruthy();
  expect(launch!.ref).toContain("сервисы запущены");
  if (archiveSha) expect(launch!.ref).toContain(`archive sha256 ${archiveSha.slice(0, 15)}`);
  const created = msg.evidence.filter((e) => e.kind === "http" && /POST \S*register → 201/.test(e.ref));
  const conflict = msg.evidence.filter((e) => e.kind === "http" && /POST \S*register → 409/.test(e.ref));
  expect(created.length).toBeGreaterThan(0);
  expect(conflict.length).toBeGreaterThan(0);
  // Same fresh address in both requests (the e-mail itself is masked into a stable fingerprint).
  expect(created.some((e) => e.excerpt?.includes(fp)), `201 request used ${fp}`).toBe(true);
  expect(conflict.some((e) => e.excerpt?.includes(fp)), `409 request used ${fp}`).toBe(true);
  expect(JSON.stringify(msg.evidence)).not.toContain(email);
  expect(msg.evidence.some((e) => e.kind === "log" && !e.ref.startsWith("запуск попытки")), "application log").toBe(true);
  const handler = msg.evidence.find((e) => e.kind === "file" && /\.py(:\d+)?/.test(e.ref));
  expect(handler, "handler code").toBeTruthy();
  expect(msg.text).toMatch(/201/);
  expect(msg.text).toMatch(/409/);
  expect(msg.text).toContain("Повторная регистрация с тем же email");

  // The same facts on the screen; the handler link opens the code of the checked version.
  await expect(reply).toContainText("201");
  await expect(reply).toContainText("409");
  await expect(reply.getByText("HTTP", { exact: true }).first()).toBeVisible();
  await expect(reply.getByText("Журнал", { exact: true }).first()).toBeVisible();
  await expect(reply.getByText("Файл", { exact: true }).first()).toBeVisible();
  const [handlerPath, handlerLines] = handler!.ref.split(":");
  await reply.getByTitle("Открыть в коде проверенной версии").first().click();
  const sheet = page.getByRole("dialog");
  await expect(sheet.getByText(handlerPath).first()).toBeVisible();
  await expect(sheet.getByText(/строк[аи] \d+/).first()).toBeVisible();
  await expect(sheet.getByText(/def |register/).first()).toBeVisible();
  await evidence(page, "story4-handler-code");
  await page.keyboard.press("Escape");
  const source = await t.get(`/api/teacher/submissions/${sid}/source/file`, { path: handlerPath });
  expect(source.binary).toBe(false);
  if (handlerLines) expect(source.total_lines).toBeGreaterThanOrEqual(Number(handlerLines.split(/[-–]/)[0]));

  // Save the check: a draft scenario with steps and the expected result.
  const scenarios = () => t.get(`/api/teacher/assignments/${aid}/scenarios`).then((r) => r.items as Scenario[]);
  const before = (await scenarios()).length;
  await askAgent(page, "Сохрани эту проверку повторной регистрации как сценарий для задания.");
  const drafted = await poll(async () => {
    const items = await scenarios();
    return items.length > before ? items[items.length - 1] : undefined;
  }, 5 * 60_000);
  expect(drafted.status).toBe("draft");
  expect(drafted.steps.length).toBeGreaterThan(0);
  expect(drafted.expected).toMatch(/409/);
  clock.lap("scenario drafted");

  await page.goto(`/teacher/assignments/${aid}`);
  const checks = page.getByRole("region", { name: "Сохранённые проверки" });
  const card = checks.getByRole("listitem").filter({ hasText: drafted.title });
  await expect(card.getByText("Черновик")).toBeVisible();
  await expect(card.getByText(`Ожидается: ${drafted.expected}`)).toBeVisible();
  for (const step of drafted.steps) await expect(card.getByText(step).first()).toBeVisible();

  // A draft is never applied: a submission made now gets no scenario.
  const early = await Api.as(m.students.s4b);
  await early.submitZip(aid, zip("users-api-correct"));
  await early.waitChecked(aid);
  expect((await scenarioResult(t, aid, m.students.s4b)).scenarios).toEqual([]);
  clock.lap("draft not applied");

  await card.getByRole("button", { name: `Утвердить проверку «${drafted.title}»` }).click();
  await expect(card.getByText("Утверждена")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("region", { name: "Сохранённые проверки" }).getByRole("listitem").filter({ hasText: drafted.title }).getByText("Утверждена")).toBeVisible();
  expect((await scenarios()).find((s) => s.id === drafted.id)?.status).toBe("approved");
  await evidence(page, "story4-scenario-approved");

  // A correct solution passes the approved scenario, with evidence of the run (never a bare title or not_checked).
  const correct = await Api.as(m.students.s4c);
  await correct.submitZip(aid, zip("users-api-correct"));
  const studentView = await correct.waitChecked(aid);
  expect(JSON.stringify(studentView)).not.toContain(drafted.title);
  const ok = await scenarioResult(t, aid, m.students.s4c);
  expect(ok.scenarios).toHaveLength(1);
  expect(ok.scenarios[0].scenario_id).toBe(drafted.id);
  expect(ok.scenarios[0].status).toBe("passed");
  expect(ok.scenarios[0].evidence.some((e) => e.kind === "http" && /409/.test(e.ref ?? ""))).toBe(true);
  await openScenarioResult(page, ok.sid, drafted.title, "Пройдено");
  await evidence(page, "story4-scenario-passed");
  clock.lap("scenario passed on correct");

  // Control: the same scenario on a solution that accepts a repeated registration (201) fails.
  const control = await Api.as(m.students.s4d);
  await control.submitZip(aid, zip("users-api-dup-201"));
  await control.waitChecked(aid);
  const bad = await scenarioResult(t, aid, m.students.s4d);
  expect(bad.scenarios).toHaveLength(1);
  expect(bad.scenarios[0].status).toBe("failed");
  expect(bad.scenarios[0].evidence.some((e) => e.kind === "http" && /register → 201/.test(e.ref ?? ""))).toBe(true);
  expect(bad.requirements.find((r) => r.text.includes("409"))?.status).toBe("failed");
  await openScenarioResult(page, bad.sid, drafted.title, "Не пройдено");
  await evidence(page, "story4-scenario-control-failed");
  clock.lap("scenario failed on control");
  clock.total();
});
