import { execFileSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { Api, poll } from "../support/api";
import { EVIDENCE, ROOT, storiesRun } from "../support/env";
import { evidence, login, loginForm, logout } from "../support/ui";

type Detection = {
  status: string;
  percent: number | null;
  probability: number | null;
  model_id: string | null;
  model_revision: string | null;
  input_fingerprint: string | null;
  attempts: number;
  checked_at: string | null;
};

const KIT = path.join(ROOT, "organizer-kit", "files");
const FINAL = ["done", "partial", "insufficient_data", "unsupported_language", "not_applicable", "disabled", "failed"];
const TEXT_MODEL = "toiletsandpaper/russian-ai-text-detector-modernbert";

/** Independent reference (e2e/tools/ai_reference.py) on the exact prepared input the service used. */
function reference(input: unknown, name: string): { probability: number; percent: number } {
  const dir = path.join(EVIDENCE, "ai-detection");
  mkdirSync(dir, { recursive: true });
  const file = path.join(dir, `${name}.json`);
  writeFileSync(file, JSON.stringify(input));
  const out = execFileSync("uv", ["run", "--script", path.join(ROOT, "e2e", "tools", "ai_reference.py"), file], {
    cwd: ROOT,
    encoding: "utf-8",
    stdio: ["ignore", "pipe", "ignore"],
  });
  return JSON.parse(out.trim().split("\n").pop()!) as { probability: number; percent: number };
}

/**
 * Spec 04 on the screens: a Russian report sent through the student's form is scored by the real ModernBERT; the
 * percent equals the independent reference in the teacher API, the submissions table and the card; sorting, 0 %
 * and 100 %, reload, a rerun on the same input; the student and another teacher get none of it.
 */
test("report AI-generation percent: student form, reference, table, card, rerun, access", async ({ page }) => {
  test.setTimeout(20 * 60_000);
  const m = storiesRun();
  const t = await Api.as(m.teacher);
  const aid = await t.publishedAssignment({
    title: `Отчёт ИИ ${m.run}`,
    discipline: m.discipline_main,
    submissionFormat: "file",
    criteria: ["Отчёт описывает стенд, измерения и выводы"],
  });

  // Generated report through the student's form (С4а), own report through the API.
  await login(page, m.students.s3a);
  await page.goto(`/student/assignments/${aid}/submit`);
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Выбрать файл" }).click();
  await (await chooser).setFiles(path.join(KIT, "report-generated.docx"));
  await expect(page.getByText(/· загружен$/)).toBeVisible();
  await page.getByRole("button", { name: "Отправить на проверку" }).click();
  await page.waitForURL(new RegExp(`/student/assignments/${aid}$`));
  const own = await Api.as(m.students.s3b);
  const file = await own.upload("submission", path.join(KIT, "report-own.pdf"));
  await own.post(`/api/student/assignments/${aid}/submissions`, { file_id: file.id });

  const generatedSid = await t.submissionId(aid, m.students.s3a);
  const ownSid = await t.submissionId(aid, m.students.s3b);
  const settled = (sid: string) =>
    poll(async () => {
      const d = (await t.get(`/api/teacher/submissions/${sid}`)).ai_detection as Detection;
      return FINAL.includes(d.status) ? d : undefined;
    }, 10 * 60_000, 5_000);
  const generated = await settled(generatedSid);
  const ownResult = await settled(ownSid);
  expect(generated.status).toBe("done");
  expect(ownResult.status).toBe("done");
  expect(generated.model_id).toBe(TEXT_MODEL);
  expect(generated.model_revision).toMatch(/^[0-9a-f]{40}$/);

  // The number is the reference computed independently on the same prepared input.
  for (const [sid, result] of [[generatedSid, generated], [ownSid, ownResult]] as const) {
    const input = await t.get(`/api/teacher/submissions/${sid}/ai-detection/input`);
    expect(input.fingerprint).toBe(result.input_fingerprint);
    const ref = reference(input, `${m.run}-${sid}`);
    expect(Math.abs(ref.probability - result.probability!)).toBeLessThan(1e-4);
    expect(result.percent).toBe(ref.percent);
  }
  expect(generated.percent).toBe(100);
  expect(ownResult.percent).toBe(0);

  // Sorting by the signal puts 100 % above 0 % (descending) and the row values match the card.
  const sorted = (await t.get(`/api/teacher/assignments/${aid}/submissions`, { sort: "ai_generation", order: "desc" }))
    .items as { submission_id: string | null; ai_generation_percent: number | null; ai_generation_status: string }[];
  const ranked = sorted.filter((r) => r.submission_id).map((r) => r.ai_generation_percent);
  expect(ranked.slice(0, 2)).toEqual([100, 0]);

  // Screens: the table and the card show the same integers; they survive a reload and a new login.
  await logout(page);
  await loginForm(page, m.teacher);
  await page.goto(`/teacher/assignments/${aid}`);
  const row = (name: RegExp) => page.getByRole("row").filter({ hasText: name });
  await expect(row(/S3A/).getByText("100 %")).toBeVisible();
  await expect(row(/S3B/).getByText("0 %")).toBeVisible();
  await evidence(page, "ai-table");
  await page.goto(`/teacher/submissions/${generatedSid}`);
  const card = page.getByRole("region", { name: /Вероятность ИИ-генерации/ });
  await expect(card.getByRole("heading", { name: "Вероятность ИИ-генерации · 100 %" })).toBeVisible();
  await expect(card).toContainText(TEXT_MODEL);
  await page.reload();
  await expect(card.getByRole("heading", { name: "Вероятность ИИ-генерации · 100 %" })).toBeVisible();
  await evidence(page, "ai-card");

  // A finished result has no button on the card (it is offered only after a failure); a rerun through the API uses
  // the stored input: same fingerprint and number, still one attempt of the work.
  await expect(card.getByRole("button", { name: /Рассчитать|Повторить расчёт/ })).toHaveCount(0);
  await t.post(`/api/teacher/submissions/${generatedSid}/ai-detection/rerun`);
  const again = await poll(async () => {
    const d = (await t.get(`/api/teacher/submissions/${generatedSid}`)).ai_detection as Detection;
    return d.checked_at !== generated.checked_at && FINAL.includes(d.status) ? d : undefined;
  }, 5 * 60_000, 5_000);
  expect(again.input_fingerprint).toBe(generated.input_fingerprint);
  expect(again.percent).toBe(generated.percent);
  expect((await t.get(`/api/teacher/submissions/${generatedSid}`)).attempts_count).toBe(1);

  // Nobody else gets it: the student (screen and API) and a teacher who is not the author.
  const student = await Api.as(m.students.s3a);
  expect(JSON.stringify(await student.get(`/api/student/assignments/${aid}/submission`))).not.toMatch(/ai_|ИИ-генерац/);
  expect(await student.status(`/api/teacher/submissions/${generatedSid}`)).toBeGreaterThanOrEqual(403);
  expect(await student.status(`/api/teacher/submissions/${generatedSid}/ai-detection/input`)).toBeGreaterThanOrEqual(403);
  const other = await Api.as(m.teacher2);
  expect(await other.status(`/api/teacher/submissions/${generatedSid}`)).toBeGreaterThanOrEqual(403);
  expect(await other.status(`/api/teacher/submissions/${generatedSid}/ai-detection/input`)).toBeGreaterThanOrEqual(403);
  await logout(page);
  await loginForm(page, m.students.s3a);
  await page.goto(`/student/assignments/${aid}`);
  await expect(page.getByRole("main")).toBeVisible();
  await expect(page.getByText(/ИИ-генерац|CodeGenDetect|ModernBERT/)).toHaveCount(0);
  await evidence(page, "ai-student-view");
});
