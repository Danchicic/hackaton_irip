import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { test } from "@playwright/test";
import { EVIDENCE, runFile } from "./env";

/**
 * Shared state of the linked stories in the run file (`e2e/.runs/<run>.json`, key `state`).
 * Story 1 writes the published assignment; story 5 reads it and checks the exact version and the edit.
 */
export interface Story1State {
  assignment_id: string;
  version_id: string;
  version_number: number;
  requirement_ids: string[];
  edited_requirement_id: string;
  edited_text: string;
  /** Submission of student s2 made in story 1: "another student's solution" for the isolation checks of story 5. */
  other_submission_id: string;
}

interface StoryState {
  story1?: Story1State;
}

function readRunJson(): Record<string, unknown> & { state?: StoryState } {
  return JSON.parse(readFileSync(runFile(process.env.E2E_RUN!), "utf-8"));
}

export function saveState<K extends keyof StoryState>(key: K, value: NonNullable<StoryState[K]>): void {
  const data = readRunJson();
  data.state = { ...(data.state ?? {}), [key]: value };
  writeFileSync(runFile(process.env.E2E_RUN!), JSON.stringify(data, null, 2));
}

export function loadState<K extends keyof StoryState>(key: K): NonNullable<StoryState[K]> {
  const value = readRunJson().state?.[key];
  if (!value) throw new Error(`run ${process.env.E2E_RUN} has no ${key}: run tests/story-1-rules.spec.ts first with the same E2E_RUN`);
  return value as NonNullable<StoryState[K]>;
}

/**
 * Wall-clock time of a story and of its stages. Every lap is written at once to the test annotations and to
 * `e2e/.evidence/<run>-timings.json`, so a failed story still leaves the time of the stages it passed.
 */
export function storyClock(story: string) {
  const started = Date.now();
  let last = started;
  const file = path.join(EVIDENCE, `${process.env.E2E_RUN}-timings.json`);
  const write = (label: string, ms: number) => {
    mkdirSync(EVIDENCE, { recursive: true });
    let all: Record<string, Record<string, number>> = {};
    try {
      all = JSON.parse(readFileSync(file, "utf-8"));
    } catch {
      /* first lap of the run */
    }
    all[story] = { ...(all[story] ?? {}), [label]: ms };
    writeFileSync(file, JSON.stringify(all, null, 2));
    test.info().annotations.push({ type: "timing", description: `${story} · ${label}: ${(ms / 1000).toFixed(1)} s` });
  };
  return {
    lap(label: string) {
      const now = Date.now();
      write(label, now - last);
      last = now;
    },
    total() {
      write("total", Date.now() - started);
    },
  };
}

/** The masked e-mail the agents put into HTTP evidence: `<email:{sha256(lowercased)[:8]}>`. */
export const emailFingerprint = (email: string) =>
  `<email:${createHash("sha256").update(email.trim().toLowerCase()).digest("hex").slice(0, 8)}>`;

/**
 * Removes the environment of an attempt (the sandbox container labelled with the attempt id), as if it had
 * expired. Only the sandbox of this test is touched; no `skillproof` service container is restarted.
 */
export function removeAttemptSandbox(attemptId: string): number {
  const ids = execFileSync("docker", ["ps", "-aq", "--filter", `label=skillproof.attempt=${attemptId}`], { encoding: "utf-8" })
    .split("\n")
    .filter(Boolean);
  if (ids.length) execFileSync("docker", ["rm", "-f", ...ids], { stdio: "ignore" });
  return ids.length;
}
