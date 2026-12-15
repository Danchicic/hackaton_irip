import path from "node:path";
import { expect, test } from "@playwright/test";
import { Api } from "../support/api";
import { FIXTURES, storiesRun } from "../support/env";
import { askAgent, editRequirement, evidence, login, publishFromWizard, requirementItems, runSteps, startAssignment } from "../support/ui";

/**
 * Story 1: a discipline rule and the methodology both become criteria with visible sources;
 * a criterion edited by the teacher survives publication; rules stay inside their discipline and teacher.
 */
test("discipline rules and methodology become criteria with sources", async ({ page }) => {
  const m = storiesRun();
  const RULE = "Ответы API не должны содержать пароль пользователя или его хеш";

  await login(page, m.teacher);
  await page.goto("/teacher/rules");
  await page.getByRole("combobox").first().selectOption({ label: m.discipline_main });
  await page.getByRole("button", { name: "Добавить правило" }).click();
  await page.getByRole("textbox", { name: "Текст правила" }).fill(RULE);
  await page.getByRole("button", { name: "Добавить", exact: true }).click();
  await expect(page.getByText("Правило добавлено")).toBeVisible();
  await expect(page.getByRole("listitem").filter({ hasText: RULE }).first()).toBeVisible();

  await startAssignment(page, {
    title: `Users API ${m.run}`,
    discipline: m.discipline_main,
    methodology: path.join(FIXTURES, "methodology", "users_api_metodichka.pdf"),
  });
  await askAgent(page, "Сформируй требования по методичке");
  const items = requirementItems(page);
  await expect(items.filter({ hasText: "Источник: Методичка" }).first()).toBeVisible();
  // Three HTTP criteria from the methodology plus the discipline rule, each with a source.
  expect(await items.count()).toBeGreaterThanOrEqual(4);
  for (const item of await items.all()) await expect(item).toContainText("Источник:");
  const fromRule = items.filter({ hasText: /Источник: .*(Память|Правило дисциплины|пароль)/ });
  await expect(fromRule.first()).toBeVisible();
  await evidence(page, "story1-draft-sources");

  const edited = "Ни один ответ API, включая ответ регистрации, не содержит пароль пользователя или его хеш.";
  await editRequirement(page, fromRule.first(), edited);
  await expect(items.filter({ hasText: edited })).toHaveCount(1);
  await publishFromWizard(page);
  await expect(page.getByText(edited)).toBeVisible();
  await evidence(page, "story1-published");
  const aid = new URL(page.url()).pathname.split("/").pop()!;

  // The edited criterion is the one the analysis of a submission uses.
  const student = await Api.as(m.students.s2);
  await student.submitZip(aid, path.join(FIXTURES, "zips", "users-api-hash-leak.zip"));
  await student.waitChecked(aid);
  const t1 = await Api.as(m.teacher);
  await page.goto(`/teacher/submissions/${await t1.submissionId(aid, m.students.s2)}`);
  const checked = page.getByRole("region", { name: "Прохождение требований" });
  await expect(checked.getByRole("listitem").filter({ hasText: edited })).toHaveCount(1);
  await evidence(page, "story1-analysis-uses-edit");

  // Isolation by teacher: the second teacher of the same discipline does not see the rule.
  await login(page, m.teacher2);
  await page.goto("/teacher/rules");
  await page.getByRole("combobox").first().selectOption({ label: m.discipline_main });
  await expect(page.getByText("Правил пока нет")).toBeVisible();
  await expect(page.getByText(RULE)).toHaveCount(0);

  // Isolation by discipline: a draft of the same teacher in the other discipline gets no rule sources.
  const t = await Api.as(m.teacher);
  const other = await t.discipline(m.discipline_other);
  const { assignment_id: id } = await t.post<{ assignment_id: string }>("/api/teacher/assignments", {
    title: `Control ${m.run}`,
    discipline_id: other.id,
    group_id: other.groupId,
    deadline_date: "2026-12-30",
    submission_format: "archive",
  });
  await login(page, m.teacher);
  await page.goto(`/teacher/assignments/new?step=2&id=${id}`);
  const reply = await askAgent(page, "Сформируй требования к REST API регистрации: 201 при регистрации, 409 при повторе");
  await expect((await runSteps(reply)).getByText("Правила дисциплины из памяти: 0")).toBeVisible();
  const draft = await t.get(`/api/teacher/assignments/${id}/draft`);
  expect(JSON.stringify(draft.requirements)).not.toContain('"kind":"memory"');
});
