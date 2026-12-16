import path from "node:path";
import { expect, test } from "@playwright/test";
import { Api, poll } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { loadState, storyClock } from "../support/run";
import { evidence, login } from "../support/ui";

type Check = { requirement_id: string; text: string; status: string | null; explanation: string | null; evidence: { kind?: string; ref?: string }[] };
type Question = { id: string; text: string; basis: string | null; reference_answer: string | null; visible_to_student: boolean };

/** A file of the checked work with optional lines: `app/server.py:60-73`, `app/storage.py`. */
const CODE_REF = /[\w./-]+\.(py|js|ts|go|java|rb|php)(:\d+([-–]\d+)?)?/;

/**
 * Story 5, linked to story 1: the analysis of a synthetic work (correct 201/409/401, but password_hash in the
 * registration answer) uses exactly the version published in story 1, including the teacher's edited criterion.
 * The HTTP checks are shown apart from the content violation with its file and lines; questions point at the
 * code and are all closed; the teacher edits one and publishes only it. The student sees exactly that one
 * question, and nothing else of the teacher's (screen, direct link, API).
 */
test("manual feedback on the story-1 assignment: leak with file and lines, one edited question published", async ({ page }) => {
  const m = storiesRun();
  const clock = storyClock("story-5");
  const story1 = loadState("story1");
  const aid = story1.assignment_id;
  const t = await Api.as(m.teacher);

  // Precondition from story 1: the published version is still the one with the teacher's edit, manual mode.
  const assignment = await t.get(`/api/teacher/assignments/${aid}`);
  expect(assignment.version_id).toBe(story1.version_id);
  expect(assignment.version_number).toBe(story1.version_number);
  expect(assignment.feedback_mode).toBe("manual");

  const s = await Api.as(m.students.s5);
  await s.submitZip(aid, path.join(FIXTURES, "zips", "users-api-hash-leak.zip"));
  const before = await s.waitChecked(aid);
  clock.lap("submission checked");
  expect(before.status).toBe("checked");
  expect(before.feedback).toEqual([]); // manual mode: nothing published yet
  expect(before.individual_questions).toEqual([]);
  const sid = await t.submissionId(aid, m.students.s5);
  const questions = await poll(async () => {
    const q = (await t.get(`/api/teacher/submissions/${sid}/individual-questions`)) as { items: Question[]; generating: boolean };
    return q.items.length > 1 && !q.generating ? q.items : undefined;
  }, 5 * 60_000);
  clock.lap("questions generated");

  // The approved criteria of exactly that version; the edited one is checked in the teacher's wording.
  const view = await t.get(`/api/teacher/submissions/${sid}`);
  const checks = view.requirements as Check[];
  expect(checks.map((r) => r.requirement_id).sort()).toEqual([...story1.requirement_ids].sort());
  const leak = checks.find((r) => r.requirement_id === story1.edited_requirement_id)!;
  expect(leak.text).toBe(story1.edited_text);
  expect(leak.status).toBe("failed");
  const leakFile = leak.evidence.find((e) => e.kind === "file" && CODE_REF.test(e.ref ?? ""));
  expect(leakFile?.ref, "the violation points at a file and lines").toMatch(/:\d+/);
  for (const code of ["201", "409", "401"]) {
    const http = checks.filter((r) => r.requirement_id !== leak.requirement_id && r.text.includes(code));
    expect(http, `one criterion for ${code}`).toHaveLength(1);
    expect(http[0].status, `${code} passes`).toBe("passed");
    expect(http[0].evidence.some((e) => e.kind === "http")).toBe(true);
  }

  // Questions are bound to the code and all closed before publication.
  for (const q of questions) {
    expect(q.visible_to_student).toBe(false);
    expect(q.basis ?? "", `basis of «${q.text}» points at the code`).toMatch(CODE_REF);
  }

  await login(page, m.teacher);
  await page.goto(`/teacher/submissions/${sid}`);
  const reqs = page.getByRole("region", { name: "Прохождение требований" });
  await expect(reqs.getByRole("listitem").filter({ hasText: story1.edited_text }).getByLabel("Не пройдено")).toBeVisible();
  for (const code of ["201", "409", "401"]) {
    const text = checks.find((r) => r.requirement_id !== leak.requirement_id && r.text.includes(code))!.text;
    await expect(reqs.getByRole("listitem").filter({ hasText: text }).first().getByLabel("Пройдено")).toBeVisible();
  }
  await evidence(page, "story5-requirements");

  const tabs = page.getByRole("region", { name: "Вопросы и замечания" });
  await tabs.getByRole("tab", { name: "Замечания студенту" }).click();
  const remark = tabs.getByRole("tabpanel").getByRole("listitem").filter({ hasText: story1.edited_text }).first();
  await expect(remark).toContainText(/Требование \d+: /);
  await expect(remark.getByText("Где в коде")).toBeVisible();
  await remark.getByTitle("Открыть в коде проверенной версии").first().click();
  const sheet = page.getByRole("dialog");
  await expect(sheet.getByText(leakFile!.ref!.split(":")[0]).first()).toBeVisible();
  await expect(sheet.getByText(/строк[аи] \d+/).first()).toBeVisible();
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
  const afterPublish = ((await t.get(`/api/teacher/submissions/${sid}/individual-questions`)) as { items: Question[] }).items;
  expect(afterPublish.filter((q) => q.visible_to_student).map((q) => q.text)).toEqual([edited]);
  clock.lap("question published");

  // Student, API: exactly the edited question; no remarks, references, other questions or teacher data.
  const after = await s.get(`/api/student/assignments/${aid}/submission`);
  expect((after.individual_questions as { text: string }[]).map((q) => q.text)).toEqual([edited]);
  expect(after.feedback).toEqual([]);
  const raw = JSON.stringify(after);
  for (const key of ["reference_answer", "teacher_summary", "evidence", "explanation", "basis", "scenarios"]) expect(raw).not.toContain(key);
  const hidden = [
    ...afterPublish.filter((q) => !q.visible_to_student).map((q) => q.text),
    ...afterPublish.map((q) => q.reference_answer).filter((x): x is string => !!x),
    ...(view.review?.teacher_summary ? [view.review.teacher_summary as string] : []),
  ];
  for (const h of hidden) expect(raw).not.toContain(h.slice(0, 40));

  // Student, API by direct URL: teacher endpoints, the source of the work and another student's work are refused.
  const other = await t.get(`/api/teacher/submissions/${story1.other_submission_id}`);
  for (const url of [
    `/api/teacher/submissions/${sid}`,
    `/api/teacher/submissions/${sid}/individual-questions`,
    `/api/teacher/submissions/${sid}/feedback`,
    `/api/teacher/submissions/${sid}/chat/messages`,
    `/api/teacher/submissions/${sid}/source/file?path=${encodeURIComponent(leakFile!.ref!.split(":")[0])}`,
    `/api/teacher/assignments/${aid}`,
    `/api/teacher/assignments/${aid}/scenarios`,
    `/api/teacher/submissions/${story1.other_submission_id}`,
    ...(other.attempt?.archive?.id ? [`/api/files/${other.attempt.archive.id}/download`] : []),
  ]) {
    const code = await s.status(url);
    expect([403, 404], `${url} → ${code}`).toContain(code);
  }

  // Student, screen: after signing in again and a refresh exactly one question, in the teacher's wording.
  await login(page, m.students.s5);
  await page.goto(`/student/assignments/${aid}`);
  await page.reload();
  await page.getByRole("tab", { name: "Вопросы по моей работе" }).click();
  const own = page.getByRole("tabpanel");
  await expect(own.getByRole("listitem")).toHaveCount(1);
  await expect(own.getByRole("listitem").first()).toHaveText(new RegExp(edited.slice(0, 40).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
  await expect(page.getByRole("region", { name: "Замечания преподавателя" })).toHaveCount(0);
  for (const h of hidden) await expect(page.getByText(h.slice(0, 40))).toHaveCount(0);
  await evidence(page, "story5-student-view");

  // Student, direct link to the teacher's page of the submission: redirected, nothing of the teacher's shown.
  await page.goto(`/teacher/submissions/${sid}`);
  await page.waitForURL((url) => !url.pathname.startsWith("/teacher"));
  for (const h of hidden) await expect(page.getByText(h.slice(0, 40))).toHaveCount(0);
  await expect(page.getByText("Прохождение требований")).toHaveCount(0);
  await evidence(page, "story5-student-direct-link");
  clock.total();
});
