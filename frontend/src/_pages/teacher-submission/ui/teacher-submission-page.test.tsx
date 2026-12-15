import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { mockHttp, problem, reply, type MockRequest } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { TeacherSubmissionPage } from "./teacher-submission-page";

jest.mock("@/shared/ws/ws-instance", () => ({ wsClient: { subscribe: () => () => undefined } }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), info: jest.fn() } }));
jest.mock("next/navigation", () => ({ useRouter: () => ({ push: jest.fn() }) }));

const SID = "11111111-1111-4111-8111-111111111111";

const submission = (overrides: Record<string, unknown> = {}) => ({
  id: SID,
  assignment: {
    id: "a1",
    title: "Лабораторная №3",
    submission_format: "github",
    discipline: { id: "d1", name: "Веб-разработка" },
    group: { id: "g1", name: "ИКБО-01-23" },
  },
  student: { id: "s1", full_name: "Алексеев Дмитрий" },
  attempt: {
    id: "at1",
    number: 1,
    kind: "github",
    status: "reviewed",
    submitted_at: "2026-12-09T18:14:00Z",
    repo_url: "https://github.com/d-alekseev/notes-api",
    commit_sha: "abc1234",
    comment: null,
    file: null,
    archive: null,
  },
  attempts_count: 1,
  metrics: { similarity_percent: 12, similarity_level: "low", ai_generation_percent: null, requirements_passed: 1, requirements_total: 2 },
  review: {
    id: "r1",
    number: 1,
    status: "completed",
    requirements_passed: 1,
    requirements_total: 2,
    teacher_summary: null,
    partial_reason: null,
    error: null,
    created_at: "2026-12-09T18:15:00Z",
    finished_at: "2026-12-09T18:20:00Z",
  },
  requirements: [
    { requirement_id: "q1", position: 1, text: "В репозитории есть README", status: "passed", explanation: null, evidence: [] },
    {
      requirement_id: "q2",
      position: 2,
      text: "Покрытие тестами не ниже 70 %",
      status: "failed",
      explanation: "фактическое покрытие 58 %",
      evidence: [{ id: "e1", kind: "test", ref: "pytest --cov", excerpt: "TOTAL 58%" }],
    },
  ],
  sandbox_status: "deployed",
  chat_id: "c1",
  scenarios: [],
  grade: null,
  ...overrides,
});

function routes(req: MockRequest, state: { visible: boolean }) {
  const base = `/teacher/submissions/${SID}`;
  if (req.method === "GET" && req.url === base) return reply(200, submission());
  if (req.url === `${base}/questions`)
    return reply(200, {
      items: [
        { id: "p1", kind: "open", position: 1, text: "Почему PUT, а не PATCH?", options: null, correct_option: null, reference_answer: "Клиент отправляет заметку целиком." },
        { id: "p2", kind: "closed", position: 2, text: "Какой код у создания?", options: ["200", "201"], correct_option: 1, reference_answer: null },
      ],
    });
  if (req.url === `${base}/individual-questions`)
    return reply(200, {
      generating: false,
      items: [
        { id: "iq1", text: "Почему обновление не покрыто тестами?", basis: "покрытие 58 %", reference_answer: null, visible_to_student: state.visible, edited_at: null, created_at: "2026-12-09T18:20:00Z" },
      ],
    });
  if (req.url === `${base}/individual-questions/visibility`) {
    state.visible = (req.data as { visible: boolean }).visible;
    return routes({ ...req, method: "GET", url: `${base}/individual-questions` }, state);
  }
  if (req.url === `${base}/feedback`) return reply(200, { items: [] });
  if (req.url === `${base}/chat/messages`) return reply(200, { chat_id: "c1", items: [] });
  if (req.method === "PUT" && req.url === `${base}/grade`) {
    const body = req.data as { value: number; comment: string | null };
    if (body.comment === "плохо") return problem(422, "validation.failed", { errors: [{ field: "body.comment", message: "Недопустимый комментарий", code: "x" }] });
    return reply(200, { value: body.value, comment: body.comment, graded_at: "2026-12-14T10:00:00Z" });
  }
  return reply(404);
}

describe("TeacherSubmissionPage", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("shows signals, requirements with evidence and reference answers", async () => {
    const user = userEvent.setup();
    server = mockHttp((req) => routes(req, { visible: false }));
    renderWithClient(<TeacherSubmissionPage submissionId={SID} />);

    expect(await screen.findByRole("heading", { level: 1, name: "Алексеев Дмитрий" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "github.com/d-alekseev/notes-api" })).toHaveAttribute("href", "https://github.com/d-alekseev/notes-api");
    expect(screen.getByText("12 %")).toBeInTheDocument();
    expect(screen.getByText("Низкий")).toBeInTheDocument();
    expect(screen.getByText("Одно не пройдено")).toBeInTheDocument();
    expect(screen.getByText("Не оценивается")).toBeInTheDocument();
    expect(screen.getByText(/Не пройдено · фактическое покрытие 58 %/)).toBeInTheDocument();
    expect(screen.queryByText("TOTAL 58%")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Показать подтверждения: Покрытие тестами не ниже 70 %" }));
    expect(screen.getByText("TOTAL 58%")).toBeInTheDocument();
    expect(await screen.findByText("Клиент отправляет заметку целиком.")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Верный ответ" }).closest("li")).toHaveTextContent("201");
    expect(screen.getByText("Виртуальная машина запущена · репозиторий развёрнут")).toBeInTheDocument();
  });

  it("publishes individual questions to the student", async () => {
    const user = userEvent.setup();
    const state = { visible: false };
    server = mockHttp((req) => routes(req, state));
    renderWithClient(<TeacherSubmissionPage submissionId={SID} />);

    await user.click(await screen.findByRole("tab", { name: "Вопросы по работе студента" }));
    expect(await screen.findByText("Почему обновление не покрыто тестами?")).toBeInTheDocument();
    expect(screen.getByText("Основание: покрытие 58 %")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Показать вопросы студенту" }));
    expect(await screen.findByRole("button", { name: "Скрыть вопросы от студента" })).toHaveAttribute("aria-pressed", "true");
    expect(state.visible).toBe(true);

    await user.click(screen.getByRole("tab", { name: "Замечания студенту" }));
    expect(await screen.findByText(/Замечаний нет/)).toBeInTheDocument();
  });

  it("validates and saves the grade, mapping API field errors", async () => {
    const user = userEvent.setup();
    server = mockHttp((req) => routes(req, { visible: false }));
    renderWithClient(<TeacherSubmissionPage submissionId={SID} />);

    const save = await screen.findByRole("button", { name: "Сохранить оценку" });
    await user.click(save);
    expect(await screen.findByText("Выберите оценку")).toBeInTheDocument();
    expect(server.calls.some((c) => c.method === "PUT")).toBe(false);

    const group = screen.getByRole("group", { name: "Оценка" });
    await user.click(within(group).getByRole("button", { name: "4" }));
    expect(within(group).getByRole("button", { name: "4" })).toHaveAttribute("aria-pressed", "true");
    await user.type(screen.getByLabelText("Комментарий студенту"), "плохо");
    await user.click(save);
    expect(await screen.findByText("Недопустимый комментарий")).toBeInTheDocument();

    await user.clear(screen.getByLabelText("Комментарий студенту"));
    await user.click(save);
    await waitFor(() =>
      expect(server!.calls.filter((c) => c.method === "PUT").at(-1)?.data).toEqual({ value: 4, comment: null }),
    );
  });

  it("edits and publishes a single question and links a remark to its criterion and code", async () => {
    const user = userEvent.setup();
    const base = `/teacher/submissions/${SID}`;
    const questions = [
      { id: "iq1", text: "Почему /register отдаёт хеш?", basis: "утечка", reference_answer: "ref-1", visible_to_student: false, edited_at: null, created_at: "2026-12-09T18:20:00Z" },
      { id: "iq2", text: "Как устроена проверка токена?", basis: "401", reference_answer: "ref-2", visible_to_student: false, edited_at: null, created_at: "2026-12-09T18:20:00Z" },
    ];
    const leak = {
      requirement_id: "q2",
      position: 2,
      text: "Ответы API не содержат хеш пароля",
      status: "failed",
      explanation: "POST /register возвращает password_hash",
      evidence: [{ id: "e2", kind: "file", ref: "app/server.py:40-42", excerpt: "body = user" }],
    };
    server = mockHttp((req) => {
      if (req.method === "GET" && req.url === base) return reply(200, submission({ requirements: [leak] }));
      if (req.url === `${base}/individual-questions`) return reply(200, { generating: false, items: questions });
      if (req.method === "PATCH" && req.url === `${base}/individual-questions/iq1`) {
        Object.assign(questions[0], req.data as object, { edited_at: "2026-12-10T10:00:00Z" });
        return reply(200, questions[0]);
      }
      if (req.url === `${base}/feedback`)
        return reply(200, { items: [{ id: "f1", requirement_id: "q2", requirement_text: leak.text, text: "Ответ регистрации раскрывает секрет", visible_to_student: false, edited_at: null }] });
      if (req.url === `${base}/source/file`)
        return reply(200, {
          source: { attempt_id: "at1", attempt_number: 1, version: "sha256:0123456789abcdef" },
          path: "app/server.py",
          content: Array.from({ length: 45 }, (_, i) => `line ${i + 1}`).join("\n"),
          total_lines: 45,
          truncated: false,
          binary: false,
        });
      if (req.url === `${base}/chat/messages`) return reply(200, { chat_id: "c1", items: [] });
      return reply(404);
    });
    renderWithClient(<TeacherSubmissionPage submissionId={SID} />);

    await user.click(await screen.findByRole("tab", { name: "Вопросы по работе студента" }));
    await user.click(await screen.findByRole("button", { name: "Изменить вопрос 1" }));
    const field = screen.getByRole("textbox", { name: "Текст вопроса" });
    await user.clear(field);
    await user.type(field, "Почему ответ /register содержит password_hash?");
    await user.click(screen.getByRole("button", { name: "Сохранить" }));
    await user.click(await screen.findByRole("button", { name: "Опубликовать вопрос 1 студенту" }));
    const patches = server.calls.filter((c) => c.method === "PATCH");
    expect(patches.map((c) => c.url)).toEqual([`${base}/individual-questions/iq1`, `${base}/individual-questions/iq1`]);
    expect(patches[1].data).toEqual({ visible_to_student: true });
    expect(questions[1].visible_to_student).toBe(false);
    expect(server.calls.some((c) => c.url.endsWith("/individual-questions/visibility"))).toBe(false);

    await user.click(screen.getByRole("tab", { name: "Замечания студенту" }));
    expect(await screen.findByText(`Требование 2: ${leak.text}`)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "app/server.py:40-42" }));
    expect(await screen.findByText(/строки 40–42 · попытка 1 · архив 0123456789ab/)).toBeInTheDocument();
    expect(screen.getByText("line 41").closest("tr")).toHaveAttribute("data-marked", "true");
    expect(screen.getByText("line 39").closest("tr")).not.toHaveAttribute("data-marked");
  });
});
