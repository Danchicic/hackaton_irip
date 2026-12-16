import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { mockHttp, reply } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { TeacherAssignmentPage } from "./teacher-assignment-page";

const subscribe = jest.fn(() => () => undefined);
jest.mock("@/shared/ws/ws-instance", () => ({ wsClient: { subscribe: (...args: unknown[]) => subscribe(...(args as [])) } }));

const AID = "22222222-2222-4222-8222-222222222222";

const detail = {
  id: AID,
  title: "Лабораторная №3 · REST API сервиса заметок",
  discipline: { id: "d1", name: "Веб-разработка" },
  group: { id: "g1", name: "ИКБО-01-23", students_count: 3 },
  deadline_at: "2026-12-18T20:59:00Z",
  deadline_date: "2026-12-18",
  submission_format: "github",
  status: "open",
  version_number: 1,
  has_draft: false,
  open_pool_visible: true,
  methodology: null,
  template: null,
  feedback_mode: "manual",
  version_id: "v1",
  requirements: [
    {
      id: "r1",
      position: 1,
      text: "Ответы API не содержат хеш пароля",
      check_hint: null,
      sources: [{ kind: "memory", ref: "m1", label: "Правило дисциплины: «Не отдавать хеш пароля»" }],
      updated_by: "agent",
      updated_at: "2026-12-01T10:00:00Z",
    },
  ],
  counters: { submitted: 2, total_students: 3, awaiting_grade: 1, graded: 1 },
};

const side = (n: string) => ({ submission_id: `sub-${n}`, attempt_id: `at-${n}`, student: { id: n, full_name: n } });
const similarity = {
  template_excluded: true,
  compared: 3,
  pairs: [
    {
      a: side("Алексеев Дмитрий"),
      b: side("Власов Игорь"),
      percent: 100,
      level: "high",
      fragments: [{ a: { path: "solution.py", start: 5, end: 14 }, b: { path: "solution.py", start: 5, end: 14 }, tokens: 60 }],
    },
  ],
};

const scenario = {
  id: "sc1",
  title: "Повторная регистрация",
  conditions: "Приложение запущено",
  steps: ["POST /register", "POST /register с тем же email"],
  expected: "409",
  evidence_ids: [],
  status: "draft",
  created_at: "2026-12-10T10:00:00Z",
};

const row = (name: string, extra: Record<string, unknown>) => ({
  student: { id: name, full_name: name },
  submission_id: "sub-" + name,
  submitted_at: "2026-12-09T18:14:00Z",
  attempt_status: "reviewed",
  review_status: "completed",
  similarity_percent: 12,
  similarity_level: "low",
  ai_generation_percent: null,
  ai_generation_status: "not_checked",
  requirements_passed: 5,
  requirements_total: 6,
  grade: null,
  ...extra,
});

describe("TeacherAssignmentPage", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("renders counters and the student table", async () => {
    server = mockHttp((req) => {
      if (req.url === `/teacher/assignments/${AID}`) return reply(200, detail);
      if (req.url === `/teacher/assignments/${AID}/scenarios`) return reply(200, { items: [scenario] });
      if (req.url === `/teacher/assignments/${AID}/similarity`) return reply(200, similarity);
      if (req.url === `/teacher/assignments/${AID}/similarity/run`) return reply(200, { compared: 3 });
      if (req.url.endsWith("/source/file"))
        return reply(200, {
          source: { attempt_id: "x", attempt_number: 1, version: "sha256:abc" },
          path: "solution.py",
          content: Array.from({ length: 16 }, (_, i) => `code ${i + 1}`).join("\n"),
          total_lines: 16,
          truncated: false,
          binary: false,
        });
      if (req.url === `/teacher/assignments/${AID}/scenarios/sc1/approve` && req.method === "POST")
        return reply(200, { ...scenario, status: "approved" });
      if (req.url === `/teacher/assignments/${AID}/submissions`)
        return reply(200, {
          total: 3,
          items: [
            row("Алексеев Дмитрий", { ai_generation_percent: 0, ai_generation_status: "done" }),
            row("Власов Игорь", { similarity_percent: 61, similarity_level: "high", requirements_passed: 6, grade: 5, ai_generation_percent: 100, ai_generation_status: "partial" }),
            row("Ершова Полина", { submission_id: null, submitted_at: null, attempt_status: null, review_status: null, similarity_percent: null, similarity_level: null, requirements_passed: null, requirements_total: null }),
          ],
        });
      return reply(404);
    });
    renderWithClient(<TeacherAssignmentPage assignmentId={AID} />);

    expect(await screen.findByRole("heading", { level: 1, name: detail.title })).toBeInTheDocument();
    expect(screen.getByText(/Веб-разработка · ИКБО-01-23 · дедлайн 18 декабря · сдача ссылкой на GitHub/)).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Сдано" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Редактировать/ })).toHaveAttribute("href", `/teacher/assignments/${AID}/edit`);
    expect(subscribe).toHaveBeenCalledWith(`assignment:${AID}`, expect.any(Function), expect.any(Function));

    const alekseev = (await screen.findByRole("link", { name: "Алексеев Дмитрий" })).closest("tr")!;
    expect(within(alekseev).getByText("5 из 6")).toBeInTheDocument();
    expect(within(alekseev).getByText("0 %")).toBeInTheDocument();
    expect(within(alekseev).getByRole("link", { name: /Оценить/ })).toHaveAttribute("href", "/teacher/submissions/sub-Алексеев Дмитрий");

    const vlasov = screen.getByRole("link", { name: "Власов Игорь" }).closest("tr")!;
    expect(within(vlasov).getByText("61 %")).toHaveAttribute("data-variant", "danger");
    expect(within(vlasov).getByText("5")).toBeInTheDocument();
    expect(within(vlasov).getByText("100 %")).toBeInTheDocument();
    expect(within(vlasov).getByText("частично")).toBeInTheDocument();

    const ershova = screen.getByText("Ершова Полина").closest("tr")!;
    expect(within(ershova).getByText("Не сдано")).toBeInTheDocument();
    expect(within(ershova).queryByRole("link")).toBeNull();

    const criteria = screen.getByRole("heading", { name: "Критерии проверки" }).closest("section")!;
    expect(within(criteria).getByText("Источник: Правило дисциплины: «Не отдавать хеш пароля»")).toBeInTheDocument();

    const checks = (await screen.findByRole("heading", { name: "Сохранённые проверки" })).closest("section")!;
    expect(within(checks).getByText("Черновик")).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(within(checks).getByRole("button", { name: "Утвердить проверку «Повторная регистрация»" }));

    const sim = screen.getByRole("heading", { name: "Сходство работ" }).closest("section")!;
    expect(within(sim).getByText(/Код из шаблона преподавателя исключён/)).toBeInTheDocument();
    expect(within(sim).getByText(/не вывод о списывании/)).toBeInTheDocument();
    expect(within(sim).getByText("100 % · Высокое")).toBeInTheDocument();
    await user.click(within(sim).getByRole("button", { name: "Запустить сравнение" }));
    expect(server!.calls.some((c) => c.method === "POST" && c.url.endsWith("/similarity/run"))).toBe(true);
    await user.click(within(sim).getByRole("button", { name: "Сравнить фрагменты: Алексеев Дмитрий и Власов Игорь" }));
    expect(await screen.findAllByText(/solution\.py/)).not.toHaveLength(0);
    expect((await screen.findAllByText("code 5"))[0].closest("tr")).toHaveAttribute("data-marked", "true");
    expect(screen.getAllByText("code 3")[0].closest("tr")).not.toHaveAttribute("data-marked");
    expect(server!.calls.some((c) => c.method === "POST" && c.url.endsWith("/scenarios/sc1/approve"))).toBe(true);
  });
});
