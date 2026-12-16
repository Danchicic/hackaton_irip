import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { ROOT, runFile } from "./env";

/**
 * Seeds one isolated set of synthetic accounts per run (idempotent: an existing run is reused).
 * The password is fresh for every new run (never a fixed one from examples). It is generated once per
 * invocation, kept only in the gitignored run file and handed to the workers through E2E_PASSWORD.
 */
export default function globalSetup(): void {
  const runs = [process.env.E2E_RUN, process.env.E2E_MEMORY_RUN].filter((run): run is string => Boolean(run));
  const existing = runs
    .filter((run) => existsSync(runFile(run)))
    .map((run) => (JSON.parse(readFileSync(runFile(run), "utf-8")) as { password: string }).password);
  if (new Set(existing).size > 1) throw new Error("E2E_RUN and E2E_MEMORY_RUN were seeded with different passwords");
  const password = existing[0] ?? process.env.E2E_PASSWORD ?? randomBytes(12).toString("base64url");
  process.env.E2E_PASSWORD = password;
  for (const run of runs) {
    if (existsSync(runFile(run))) continue;
    execFileSync("uv", ["run", "--project", `${ROOT}/agents`, "python", `${ROOT}/e2e/seed/prepare.py`, "--run", run], {
      cwd: ROOT,
      stdio: "inherit",
      env: { ...process.env, E2E_PASSWORD: password },
    });
  }
}
