import path from "node:path";
import { expect, test } from "@playwright/test";
import { Api } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { saveState, storyClock } from "../support/run";
import { askAgent, editRequirement, evidence, login, publishFromWizard, requirementItems, runSteps, startAssignment } from "../support/ui";

type Source = { kind: string; label: string | null; ref: string | null };
type Requirement = { id: string; position: number; text: string; sources: Source[] };

/** The three HTTP criteria of the methodology (section 3) and the discipline rule, recognised by content. */
const HTTP_CRITERIA: { name: string; match: RegExp }[] = [
  { name: "201 on a new registration", match: /201/ },
  { name: "409 on a repeated email", match: /409/ },
  { name: "401 on GET /users without authorization", match: /401/ },
];
const RULE = "Ответы API не должны содержать пароль пользователя или его хеш";
const isRuleCriterion = (r: Requirement) => /парол|хеш|hash/i.test(r.text) && !/201|409|401/.test(r.text);

/**
 * Story 1: a discipline rule and the methodology both become criteria with correct sources; a criterion edited
 * by the teacher survives publication, a reload and reopening; the analysis uses the edited wording; rules stay
 * inside their discipline and teacher. The published assignment (manual feedback) is handed to story 5.
 */
test("discipline rules and methodology become criteria with sources", async ({ page }) => {
  const m = storiesRun();
  const clock = storyClock("story-1");
  const t = await Api.as(m.teacher);

  await login(page, m.teacher);
  await page.goto("/teacher/rules");
  await page.getByRole("combobox").first().selectOption({ label: m.discipline_main });
  await page.getByRole("button", { name: "Добавить правило" }).click();
  await page.getByRole("textbox", { name: "Текст правила" }).fill(RULE);
  await page.getByRole("button", { name: "Добавить", exact: true }).click();
  await expect(page.getByText("Правило добавлено")).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: RULE }).first()).toBeVisible();
  clock.lap("rule added");

  // The rule applies at once: the very next draft of this discipline uses it.
  const id = await startAssignment(page, {
    title: `Users API ${m.run}`,
    discipline: m.discipline_main,
    methodology: path.join(FIXTURES, "methodology", "users_api_metodichka.pdf"),
    feedbackManual: true,
  });
  await askAgent(page, "Сформируй требования по методичке");
  clock.lap("draft generated");
  const items = requirementItems(page);
  await expect(items.filter({ hasText: "Источник: Методичка" }).first()).toBeVisible();
  for (const item of await items.all()) await expect(item).toContainText("Источник:");

  // Content and source of every criterion, not only the count: each HTTP point comes from the methodology,
  // the password rule comes from the discipline memory.
  const draft = (await t.get(`/api/teacher/assignments/${id}/draft`)) as { requirements: Requirement[]; feedback_mode?: string };
  for (const c of HTTP_CRITERIA) {
    const found = draft.requirements.filter((r) => c.match.test(r.text));
    expect(found, `exactly one criterion: ${c.name}`).toHaveLength(1);
    expect(found[0].sources.map((s) => s.kind), `${c.name} comes from the methodology`).toContain("methodology");
    expect(found[0].sources.map((s) => s.kind)).not.toContain("memory");
  }
  const ruleCriteria = draft.requirements.filter(isRuleCriterion);
  expect(ruleCriteria, "one criterion from the discipline rule").toHaveLength(1);
  expect(ruleCriteria[0].sources.map((s) => s.kind)).toContain("memory");
  const fromRule = items.filter({ hasText: ruleCriteria[0].text }).first();
  await expect(fromRule).toContainText(/Источник: .*(Правило дисциплины|Память)/);
  await evidence(page, "story1-draft-sources");

  const edited = "Ни один ответ API, включая ответ регистрации, не содержит пароль пользователя или его хеш.";
  await editRequirement(page, fromRule, edited);
  await expect(items.filter({ hasText: edited })).toHaveCount(1);
  await publishFromWizard(page);
  await expect(page.getByText(edited)).toBeVisible();
  const aid = new URL(page.url()).pathname.split("/").pop()!;
  expect(aid).toBe(id);
  clock.lap("published");

  // Refresh and reopen: the published text and version stay the same.
  const published = (await t.get(`/api/teacher/assignments/${aid}`)) as {
    version_id: string;
    version_number: number;
    feedback_mode: string;
    requirements: Requirement[];
  };
  expect(published.version_number).toBe(1);
  expect(published.feedback_mode).toBe("manual");
  const editedReq = published.requirements.find((r) => r.text === edited);
  expect(editedReq, "the edited wording is in the published version").toBeTruthy();
  for (const c of HTTP_CRITERIA) expect(published.requirements.filter((r) => c.match.test(r.text))).toHaveLength(1);
  await page.reload();
  await expect(page.getByText(edited)).toBeVisible();
  await page.goto("/teacher");
  await page.goto(`/teacher/assignments/${aid}`);
  await expect(page.getByText(edited)).toBeVisible();
  const reopened = (await t.get(`/api/teacher/assignments/${aid}`)) as typeof published;
  expect(reopened.version_id).toBe(published.version_id);
  expect(reopened.version_number).toBe(1);
  expect(reopened.requirements.map((r) => [r.id, r.text])).toEqual(published.requirements.map((r) => [r.id, r.text]));
  await evidence(page, "story1-published");

  // The edited criterion is the one the analysis of a submission uses (same id, same wording).
  const student = await Api.as(m.students.s2);
  await student.submitZip(aid, path.join(FIXTURES, "zips", "users-api-hash-leak.zip"));
  await student.waitChecked(aid);
  clock.lap("first submission checked");
  const s2Submission = await t.submissionId(aid, m.students.s2);
  const view = await t.get(`/api/teacher/submissions/${s2Submission}`);
  const checkedIds = (view.requirements as { requirement_id: string; text: string }[]).map((r) => r.requirement_id).sort();
  expect(checkedIds).toEqual(published.requirements.map((r) => r.id).sort());
  const checkedEdit = (view.requirements as { requirement_id: string; text: string; status: string | null }[]).find(
    (r) => r.requirement_id === editedReq!.id,
  );
  expect(checkedEdit?.text).toBe(edited);
  expect(checkedEdit?.status).not.toBeNull();
  await page.goto(`/teacher/submissions/${s2Submission}`);
  const checked = page.getByRole("region", { name: "Прохождение требований" });
  await expect(checked.getByRole("listitem").filter({ hasText: edited })).toHaveCount(1);
  await evidence(page, "story1-analysis-uses-edit");

  saveState("story1", {
    assignment_id: aid,
    version_id: published.version_id,
    version_number: published.version_number,
    requirement_ids: published.requirements.map((r) => r.id),
    edited_requirement_id: editedReq!.id,
    edited_text: edited,
    other_submission_id: s2Submission,
  });

  // Isolation by teacher: the second teacher of the same discipline does not see the rule.
  await login(page, m.teacher2);
  await page.goto("/teacher/rules");
  await page.getByRole("combobox").first().selectOption({ label: m.discipline_main });
  await expect(page.getByText("Правил пока нет")).toBeVisible();
  await expect(page.getByText(RULE)).toHaveCount(0);
  const t2 = await Api.as(m.teacher2);
  expect(await t2.status(`/api/teacher/assignments/${aid}`)).toBeGreaterThanOrEqual(403);

  // Isolation by discipline: a draft of the same teacher in the other discipline gets no rule sources.
  const other = await t.discipline(m.discipline_other);
  const { assignment_id: controlId } = await t.post<{ assignment_id: string }>("/api/teacher/assignments", {
    title: `Control ${m.run}`,
    discipline_id: other.id,
    group_id: other.groupId,
    deadline_date: "2026-12-30",
    submission_format: "archive",
  });
  await login(page, m.teacher);
  await page.goto(`/teacher/assignments/new?step=2&id=${controlId}`);
  const reply = await askAgent(page, "Сформируй требования к REST API регистрации: 201 при регистрации, 409 при повторе");
  await expect((await runSteps(reply)).getByText("Правила дисциплины из памяти: 0")).toBeVisible();
  const control = (await t.get(`/api/teacher/assignments/${controlId}/draft`)) as { requirements: Requirement[] };
  expect(control.requirements.length).toBeGreaterThan(0);
  for (const r of control.requirements) expect(r.sources.map((s) => s.kind)).not.toContain("memory");
  expect(control.requirements.filter(isRuleCriterion)).toHaveLength(0);
  clock.lap("isolation checked");
  clock.total();
});
