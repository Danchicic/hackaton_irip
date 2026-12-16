import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
export const FIXTURES = path.join(ROOT, "e2e", "fixtures");
export const EVIDENCE = path.join(ROOT, "e2e", ".evidence");

export const runFile = (run: string) => path.join(ROOT, "e2e", ".runs", `${run}.json`);

export interface RunMeta {
  run: string;
  password: string;
  group: string;
  discipline_main: string;
  discipline_other: string;
  teacher: string;
  teacher2: string;
  students: Record<"s2" | "s2f" | "s4a" | "s4b" | "s4c" | "s4d" | "s5" | "s3a" | "s3b" | "s3c", string>;
}

// The run ids are fixed per process so that the global setup and the workers agree on them.
const stamp = new Date().toISOString().replace(/\D/g, "").slice(4, 12);
process.env.E2E_RUN ??= `pw${stamp}`;
process.env.E2E_MEMORY_RUN ??= `pwm${stamp}`;

export const loadRun = (run: string): RunMeta => JSON.parse(readFileSync(runFile(run), "utf-8")) as RunMeta;
export const storiesRun = () => loadRun(process.env.E2E_RUN!);
export const memoryRun = () => loadRun(process.env.E2E_MEMORY_RUN!);
