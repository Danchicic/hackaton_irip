import { defineConfig, devices } from "@playwright/test";
import "./support/env"; // fixes the run ids before workers start

/**
 * Browser e2e against the running compose stack (http://localhost:8080) with the real model.
 * Every run seeds its own synthetic accounts (see support/global-setup.ts); nothing else is touched.
 * The model and the sandbox are slow: tests have generous timeouts and run one at a time.
 */
export default defineConfig({
  testDir: "./tests",
  globalSetup: "./support/global-setup.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 20 * 60_000,
  expect: { timeout: 30_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8080",
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    viewport: { width: 1440, height: 900 },
    screenshot: "on",
    trace: "retain-on-failure",
    actionTimeout: 30_000,
    navigationTimeout: 60_000,
  },
  projects: [
    {
      name: "chrome",
      // The locally installed Chrome; `npx playwright install chromium` and dropping `channel` works too.
      use: { ...devices["Desktop Chrome"], channel: process.env.E2E_CHANNEL ?? "chrome", viewport: { width: 1440, height: 900 } },
    },
  ],
});
