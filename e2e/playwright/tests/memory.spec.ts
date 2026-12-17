import { execFileSync } from "node:child_process";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { Api, poll } from "../support/api";
import { COMPOSE, FIXTURES, ROOT, memoryRun } from "../support/env";
import {
  askAgent,
  editRequirement,
  evidence,
  login,
  publishFromWizard,
  requirementItems,
  runSteps,
  setMemoryContext,
  startAssignment,
} from "../support/ui";

/**
 * Long-term teacher memory, main scenario (docs/specs/skillproof-long-term-memory.md). The profile is
 * filled only by the teacher's own replies in two assignment chats; nothing is written through settings.
 */
test.describe.configure({ mode: "serial" });

const pdf = (name: string) => path.join(FIXTURES, "methodology", name);
let draftC = ""; // shared by the two serial tests
type Pref = { id: string; state: string; scope: string; version: number; statement: string; basis: { assignment_title: string }[] };

async function preferences(t: Api): Promise<Pref[]> {
  return (await t.get<{ items: Pref[] }>("/api/teacher/profile/preferences")).items;
}

async function workWithReply(page: Page, title: string, discipline: string, file: string, reply: string) {
  const id = await startAssignment(page, { title, discipline, methodology: pdf(file) });
  await askAgent(page, "Сформируй требования по методичке");
  await askAgent(page, reply);
  // The point the reply produced or changed is traceable to the chat.
  await expect(requirementItems(page).filter({ hasText: /Источник:.*(Чат|Сообщение преподавателя)/ }).first()).toBeVisible();
  return id;
}

test("two replies become one preference that shapes the third draft", async ({ page }) => {
  const m = memoryRun();
  const t = await Api.as(m.teacher);
  await login(page, m.teacher);

  // A: a reply about state after a refused registration → one observation, not used yet.
  await workWithReply(
    page,
    `Регистрация ${m.run}`,
    m.discipline_main,
    "memory_a_registration.pdf",
    "А если в базе всё-таки появится второй пользователь с тем же email? Сравни список пользователей до и после повторной регистрации.",
  );
  await publishFromWizard(page);
  const observed = await poll(async () => (await preferences(t)).find((p) => p.state === "observed"), 5 * 60_000, 5000);
  expect(observed.basis).toHaveLength(1);
  await page.goto("/teacher/rules");
  await expect(page.getByText("Замечено один раз")).toBeVisible();
  await evidence(page, "memory-after-A");

  // B: other wording, same habit → the same preference becomes active with two assignments.
  await workWithReply(
    page,
    `Бронирование ${m.run}`,
    m.discipline_main,
    "memory_b_booking.pdf",
    "Место уже занято первым клиентом. Как убедимся, что после отказа второму клиенту (409) место осталось за первым?",
  );
  await publishFromWizard(page);
  const active = await poll(async () => (await preferences(t)).find((p) => p.id === observed.id && p.state === "active"), 5 * 60_000, 5000);
  expect(active.basis).toHaveLength(2);
  expect(active.scope).toBe("general");
  expect(await preferences(t)).toHaveLength(1);
  await page.goto("/teacher/rules");
  await expect(page.getByText("Учитывается")).toBeVisible();
  await expect(page.getByText(/Основание: 2 задания/)).toBeVisible();
  await evidence(page, "memory-after-B");

  // Restart the agent service (the profile must survive it) and sign in again.
  if (process.env.E2E_RESTART_AGENTS !== "0") {
    execFileSync("docker", [...COMPOSE, "restart", "agents", "agents-worker"], { cwd: ROOT, stdio: "inherit" });
    const health = () =>
      execFileSync("docker", [...COMPOSE, "ps", "agents", "--format", "{{.Status}}"], { cwd: ROOT, encoding: "utf-8" });
    await poll(async () => health().includes("(healthy)"), 120_000, 3000);
  }
  await login(page, m.teacher);

  // C: second discipline, clean chat, no hint → the draft contains the habit with explanation and source.
  draftC = await startAssignment(page, { title: `Запись на курсы ${m.run}`, discipline: m.discipline_other, methodology: pdf("memory_c_courses.pdf") });
  const reply = await askAgent(page, "Сформируй требования по методичке");
  await expect((await runSteps(reply)).getByText("Предпочтения из профиля: 1")).toBeVisible();
  const fromProfile = requirementItems(page).filter({ hasText: /Источник: Ваш подход, подтверждённый в 2 заданиях: .+ Здесь: / });
  await expect(fromProfile).toHaveCount(1);
  await expect(fromProfile).toContainText(/участник/i);
  // The new session sees the preference, not the chats of A and B.
  await expect(page.getByRole("log", { name: "Сообщения" })).not.toContainText(/email|брон/i);
  await expect(page.getByRole("region", { name: "Требования" })).not.toContainText(/email|брон/i);
  await evidence(page, "memory-C-draft");

  // Control: the same request with the profile switched off reads no preferences and cites none.
  await startAssignment(page, { title: `Контроль без памяти ${m.run}`, discipline: m.discipline_other, methodology: pdf("memory_c_courses.pdf") });
  await setMemoryContext(page, false);
  const off = await askAgent(page, "Сформируй требования по методичке");
  await expect((await runSteps(off)).getByText(/Предпочтения из профиля/)).toHaveCount(0);
  await expect(requirementItems(page).filter({ hasText: "Ваш подход" })).toHaveCount(0);
  await evidence(page, "memory-off-control");
});

test("an edited suggestion is published; a deleted preference is no longer used", async ({ page }) => {
  const m = memoryRun();
  const t = await Api.as(m.teacher);
  await login(page, m.teacher);
  expect(draftC).not.toBe("");

  await page.goto(`/teacher/assignments/new?step=2&id=${draftC}`);
  const item = requirementItems(page).filter({ hasText: "Ваш подход" }).first();
  const edited = "После отказа в записи на заполненный курс состав участников курса остаётся прежним.";
  await editRequirement(page, item, edited, "Получить участников курса, попробовать записать ещё одного студента, убедиться в отказе и неизменном составе.");
  await publishFromWizard(page);
  await expect(page.getByText(edited)).toBeVisible();
  const published = await t.get(`/api/teacher/assignments/${draftC}`);
  const point = (published.requirements as { text: string; sources: { kind: string }[] }[]).find((r) => r.text === edited);
  expect(point?.sources.map((s) => s.kind).sort()).toEqual(["manual", "profile"]);

  await page.goto("/teacher/rules");
  await page.getByRole("button", { name: /^Удалить вывод/ }).click();
  await page.getByRole("button", { name: "Удалить из профиля" }).click();
  await expect(page.getByText("Пока ничего не замечено")).toBeVisible();
  await evidence(page, "memory-deleted");

  await startAssignment(page, { title: `Следующее задание ${m.run}`, discipline: m.discipline_other, methodology: pdf("memory_c_courses.pdf") });
  const next = await askAgent(page, "Сформируй требования по методичке");
  await expect((await runSteps(next)).getByText("Предпочтения из профиля: 0")).toBeVisible();
  await expect(requirementItems(page).filter({ hasText: "Ваш подход" })).toHaveCount(0);
});
