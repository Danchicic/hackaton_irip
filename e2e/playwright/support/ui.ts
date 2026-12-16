import path from "node:path";
import { type Locator, type Page, expect } from "@playwright/test";
import { PASSWORD } from "./api";
import { EVIDENCE } from "./env";

export async function login(page: Page, user: string): Promise<void> {
  await page.context().clearCookies();
  await page.goto("/login");
  await page.getByRole("textbox", { name: "Логин" }).fill(user);
  await page.getByRole("textbox", { name: "Пароль" }).fill(PASSWORD);
  await page.getByRole("button", { name: "Войти" }).click();
  await page.waitForURL(/\/(teacher|student)(\/|$)/);
}

export async function evidence(page: Page, name: string): Promise<void> {
  await page.screenshot({ path: path.join(EVIDENCE, `${process.env.E2E_RUN}-${name}.png`), fullPage: true });
}

/** Wizard step 1 → step 2. Returns the draft id from the URL. */
export async function startAssignment(
  page: Page,
  opts: { title: string; discipline: string; methodology?: string; feedbackManual?: boolean },
): Promise<string> {
  await page.goto("/teacher/assignments/new");
  await page.getByRole("textbox", { name: "Название" }).fill(opts.title);
  await page.getByRole("combobox", { name: "Дисциплина" }).selectOption(opts.discipline);
  await page.getByRole("textbox", { name: "Дедлайн" }).fill("30.12.2026");
  await page.getByRole("button", { name: /ZIP-архив проекта/ }).click();
  if (opts.feedbackManual !== undefined) {
    const mode = opts.feedbackManual ? /После просмотра преподавателем/ : /Автоматическая ограниченная/;
    await page.getByRole("radio", { name: mode }).check();
    await expect(page.getByRole("radio", { name: mode })).toBeChecked();
  }
  if (opts.methodology) {
    const chooser = page.waitForEvent("filechooser");
    await page.getByRole("button", { name: "Загрузить методичку" }).click();
    await (await chooser).setFiles(opts.methodology);
    await expect(page.getByText(path.basename(opts.methodology))).toBeVisible();
    await expect(page.getByText(/загружено/)).toBeVisible();
  }
  await page.getByRole("button", { name: "Далее" }).click();
  await page.waitForURL(/step=2&id=/);
  return new URL(page.url()).searchParams.get("id")!;
}

/** Sends a message to the agent chat on the current page and waits for the reply to finish. */
export async function askAgent(page: Page, text: string): Promise<Locator> {
  const log = page.getByRole("log", { name: "Сообщения" });
  const replies = log.getByText("Агент:", { exact: true });
  // While a dialog (e.g. the code sheet) is open or still closing, the rest of the page is hidden from the
  // accessibility tree and the log would count zero replies.
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const before = await replies.count();
  await page.getByRole("textbox", { name: "Сообщение агенту" }).fill(text);
  // The composer accepts a message only after the chat history (and chat_id) has loaded.
  const send = page.getByRole("button", { name: "Отправить", exact: true });
  await expect(send).toBeEnabled();
  await send.click();
  await expect(replies).toHaveCount(before + 1);
  await expect(page.getByText("Агент отвечает…")).toBeHidden({ timeout: 8 * 60_000 });
  return replies.nth(before).locator("..");
}

export async function setMemoryContext(page: Page, on: boolean): Promise<void> {
  await page.getByRole("button", { name: /^Контекст/ }).click();
  const item = page.getByRole("menuitemcheckbox", { name: /Личностный профиль/ });
  if ((await item.getAttribute("aria-checked")) !== String(on)) await item.click();
  await expect(item).toHaveAttribute("aria-checked", String(on));
  await page.keyboard.press("Escape");
}

export const requirementItems = (page: Page) => page.getByRole("region", { name: "Требования" }).getByRole("listitem");

export async function editRequirement(page: Page, item: Locator, text: string, check?: string): Promise<void> {
  await item.getByRole("button", { name: /^Действия: требование/ }).click();
  await page.getByRole("menuitem", { name: "Изменить" }).click();
  const dialog = page.getByRole("dialog", { name: "Изменить требование" });
  await dialog.getByRole("textbox", { name: "Формулировка" }).fill(text);
  if (check !== undefined) await dialog.getByRole("textbox", { name: /Как проверять/ }).fill(check);
  await dialog.getByRole("button", { name: "Сохранить" }).click();
  await expect(dialog).toBeHidden();
}

/** From wizard step 2 through the remaining steps to publication. Returns on the assignment page. */
export async function publishFromWizard(page: Page): Promise<void> {
  for (let step = 2; step < 4; step++) {
    await page.getByRole("link", { name: "Далее" }).click();
    await page.waitForURL(new RegExp(`step=${step + 1}`));
  }
  await page.getByRole("button", { name: "Опубликовать студентам" }).click();
  await page.waitForURL(/\/teacher\/assignments\/[^/?]+$/);
}

/** Expands the collapsed «Ход работы» of a finished reply and returns its text. */
export async function runSteps(reply: Locator): Promise<Locator> {
  const summary = reply.getByText("Ход работы", { exact: true });
  if (await summary.isVisible()) await summary.click();
  return reply;
}

/** Logout through the header menu (the way a user switches roles in one browser). */
export async function logout(page: Page): Promise<void> {
  await page.getByRole("button", { name: /меню пользователя/ }).click();
  await page.getByRole("menuitem", { name: "Выйти" }).click();
  await page.waitForURL(/\/login$/);
}

/** Login through the visible form without clearing cookies (keeps the browser history and tabs). */
export async function loginForm(page: Page, user: string): Promise<void> {
  if (!/\/login$/.test(page.url())) await page.goto("/login");
  await page.getByRole("textbox", { name: "Логин" }).fill(user);
  await page.getByRole("textbox", { name: "Пароль" }).fill(PASSWORD);
  await page.getByRole("button", { name: "Войти" }).click();
  await page.waitForURL(/\/(teacher|student)(\/|$)/);
}

/** The page does not scroll sideways: nothing sticks out of the viewport (narrow screens). */
export async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const overflow = await page.evaluate(() => {
    const width = document.documentElement.clientWidth;
    const scroll = document.documentElement.scrollWidth;
    // wide tables and code scroll sideways inside their own container by design, decorative parts are hidden
    // from assistive technology; anything else sticking out is cut off
    const inScroller = (el: Element) => el.closest('[data-slot="table-container"], pre, [aria-hidden="true"]') !== null;
    const clipped = (el: Element) => {
      for (let p = el.parentElement; p; p = p.parentElement) {
        if (p.getBoundingClientRect().right <= width + 1 && getComputedStyle(p).overflowX !== "visible") return p;
      }
      return null;
    };
    const sticking = [...document.body.querySelectorAll("*")]
      .filter((el) => {
        const r = el.getBoundingClientRect();
        if (r.width === 0 || inScroller(el) || getComputedStyle(el).position === "fixed") return false;
        // sticks out of the viewport, or out of a clipping parent that itself fits (hidden by a scroll area)
        const parent = clipped(el);
        return r.right > width + 1 || (parent !== null && r.right > parent.getBoundingClientRect().right + 1);
      })
      .slice(0, 5)
      .map((el) => `${el.tagName.toLowerCase()} "${(el.textContent ?? "").trim().slice(0, 40)}" right=${Math.round(el.getBoundingClientRect().right)}`);
    return { width, scroll, sticking };
  });
  expect(overflow.sticking, `elements outside ${overflow.width}px`).toEqual([]);
  expect(overflow.scroll).toBeLessThanOrEqual(overflow.width);
}
