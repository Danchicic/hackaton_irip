import { readFileSync } from "node:fs";
import path from "node:path";
import { type APIRequestContext, request } from "@playwright/test";

const BASE_URL = process.env.E2E_BASE_URL ?? "http://localhost:8080";
/** Set by global-setup for this invocation (fresh per run, stored in the gitignored run file). */
export const PASSWORD = process.env.E2E_PASSWORD ?? "";

type Json = Record<string, any>; // eslint-disable-line @typescript-eslint/no-explicit-any

/**
 * Thin client of the public `/api` (the same one the browser uses). Tests use it only to prepare
 * preconditions and to read what the UI cannot show (e.g. that a field is absent from a student response).
 */
export class Api {
  private constructor(private readonly ctx: APIRequestContext) {}

  static async as(login: string, password = PASSWORD): Promise<Api> {
    const anon = await request.newContext({ baseURL: BASE_URL });
    const res = await anon.post("/api/auth/login", { data: { login, password } });
    if (!res.ok()) throw new Error(`login ${login}: ${res.status()}`);
    const { access_token: token } = (await res.json()) as { access_token: string };
    await anon.dispose();
    return new Api(await request.newContext({ baseURL: BASE_URL, extraHTTPHeaders: { Authorization: `Bearer ${token}` } }));
  }

  async raw(method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE", url: string, data?: unknown, headers?: Record<string, string>) {
    return this.ctx.fetch(url, { method, data, headers });
  }

  async get<T = Json>(url: string, params?: Record<string, string>): Promise<T> {
    const res = await this.ctx.get(url, { params });
    if (!res.ok()) throw new Error(`GET ${url}: ${res.status()} ${await res.text()}`);
    return (await res.json()) as T;
  }

  async post<T = Json>(url: string, data?: unknown): Promise<T> {
    const res = await this.ctx.post(url, { data });
    if (!res.ok()) throw new Error(`POST ${url}: ${res.status()} ${await res.text()}`);
    return (res.status() === 204 ? undefined : await res.json()) as T;
  }

  async put<T = Json>(url: string, data: unknown): Promise<T> {
    const res = await this.ctx.put(url, { data });
    if (!res.ok()) throw new Error(`PUT ${url}: ${res.status()} ${await res.text()}`);
    return (await res.json()) as T;
  }

  async patch<T = Json>(url: string, data: unknown): Promise<T> {
    const res = await this.ctx.patch(url, { data });
    if (!res.ok()) throw new Error(`PATCH ${url}: ${res.status()} ${await res.text()}`);
    return (await res.json()) as T;
  }

  async upload(kind: string, file: string): Promise<{ id: string }> {
    const res = await this.ctx.post("/api/files", {
      multipart: { kind, file: { name: path.basename(file), mimeType: "application/octet-stream", buffer: readFileSync(file) } },
    });
    if (!res.ok()) throw new Error(`upload ${file}: ${res.status()} ${await res.text()}`);
    return (await res.json()) as { id: string };
  }

  async discipline(name: string): Promise<{ id: string; groupId: string }> {
    const load = await this.get<{ disciplines: { id: string; name: string; groups: { id: string }[] }[] }>("/api/teacher/teaching-load");
    const d = load.disciplines.find((x) => x.name === name);
    if (!d) throw new Error(`no discipline ${name}`);
    return { id: d.id, groupId: d.groups[0].id };
  }

  /** Creates a draft with the given criteria and publishes it (precondition for the review stories). */
  async publishedAssignment(opts: {
    title: string;
    discipline: string;
    criteria: string[];
    feedbackMode?: "auto" | "manual";
    submissionFormat?: "archive" | "file" | "github";
    methodology?: string;
    template?: string;
    questions?: { kind: "open"; text: string; reference_answer?: string }[];
  }): Promise<string> {
    const d = await this.discipline(opts.discipline);
    const body: Json = {
      title: opts.title,
      discipline_id: d.id,
      group_id: d.groupId,
      deadline_date: "2026-12-30",
      submission_format: opts.submissionFormat ?? "archive",
      feedback_mode: opts.feedbackMode ?? "auto",
    };
    if (opts.methodology) body.methodology_file_id = (await this.upload("methodology", opts.methodology)).id;
    if (opts.template) body.template_file_id = (await this.upload("template", opts.template)).id;
    const { assignment_id: id } = await this.post<{ assignment_id: string }>("/api/teacher/assignments", body);
    for (const text of opts.criteria) await this.post(`/api/teacher/assignments/${id}/draft/requirements`, { text });
    for (const q of opts.questions ?? []) await this.post(`/api/teacher/assignments/${id}/draft/questions`, q);
    await this.post(`/api/teacher/assignments/${id}/publish`);
    return id;
  }

  /** Status code of a request that must be refused (access checks). */
  async status(url: string): Promise<number> {
    return (await this.ctx.get(url)).status();
  }

  async submitZip(assignmentId: string, zip: string): Promise<void> {
    const f = await this.upload("project_archive", zip);
    await this.post(`/api/student/assignments/${assignmentId}/submissions`, { file_id: f.id });
  }

  /** Waits for the automatic check of the student's latest attempt to leave the running states. */
  async waitChecked(assignmentId: string, timeoutMs = 15 * 60_000): Promise<Json> {
    return poll(async () => {
      const sub = await this.get(`/api/student/assignments/${assignmentId}/submission`);
      return ["deploying", "reviewing"].includes(sub.status) ? undefined : sub;
    }, timeoutMs, 10_000);
  }

  async submissionId(assignmentId: string, studentLogin?: string): Promise<string> {
    const rows = (await this.get(`/api/teacher/assignments/${assignmentId}/submissions`)).items as Json[];
    // "Студент S2" must not match "Студент S2F": the key is followed by a non-alphanumeric character.
    const key = studentLogin ? new RegExp(`Студент ${studentLogin.split("_")[1].toUpperCase()}(?![A-Z0-9])`) : null;
    const row = rows.find((r) => r.submission_id && (!key || key.test(JSON.stringify(r.student))));
    if (!row) throw new Error("no submission");
    return row.submission_id as string;
  }
}

export async function poll<T>(fn: () => Promise<T | undefined | null | false>, timeoutMs: number, everyMs = 3000): Promise<T> {
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    const value = await fn();
    if (value) return value;
    if (Date.now() > deadline) throw new Error(`timed out after ${timeoutMs} ms`);
    await new Promise((r) => setTimeout(r, everyMs));
  }
}
