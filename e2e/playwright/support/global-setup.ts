import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { ROOT, runFile } from "./env";

/** Seeds one isolated set of synthetic accounts per run (idempotent: an existing run is reused). */
export default function globalSetup(): void {
  for (const run of [process.env.E2E_RUN, process.env.E2E_MEMORY_RUN]) {
    if (!run || existsSync(runFile(run))) continue;
    execFileSync("uv", ["run", "--project", `${ROOT}/agents`, "python", `${ROOT}/e2e/seed/prepare.py`, "--run", run], {
      cwd: ROOT,
      stdio: "inherit",
    });
  }
}
