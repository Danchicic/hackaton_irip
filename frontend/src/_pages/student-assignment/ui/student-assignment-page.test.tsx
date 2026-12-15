import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { ApiSchema } from "@/shared/api";
import { mockHttp, problem, reply, type MockRequest } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";
import type { UseChannelOptions, WsEvent } from "@/shared/ws";

import { StudentAssignmentPage } from "./student-assignment-page";

let searchParams = new URLSearchParams();
jest.mock("next/navigation", () => ({
  useSearchParams: () => searchParams,
  useRouter: () => ({ push: jest.fn() }),
}));

// WebSocket: перехватываем подписку и отдаём события вручную
const channelHandlers = new Map<string, UseChannelOptions>();
jest.mock("@/shared/ws", () => {
  const actual = jest.requireActual("@/shared/ws");
  return {
    ...actual,
    useChannel: (channel: string, options: UseChannelOptions) => {
      channelHandlers.set(channel, options);
    },
  };
});

const AID = "a1";

type Assignment = ApiSchema<"StudentAssignment">;
type Submission = ApiSchema<"StudentSubmission">;
type Stage = ApiSchema<"PipelineStage">;

const assignment = (overrides: Partial<Assignment> = {}): Assignment => ({
  id: AID,
  title: "Лабораторная №3 · REST API сервиса заметок",
  discipline: { id: "d1", name: "Веб-разработка" },
  teacher: { id: "t1", full_name: "Тестова Анна Сергеевна", short_name: "Анна Сергеевна" },
  deadline_at: "2099-12-18T20:59:59Z",
  deadline_date: "2099-12-18",
  seconds_left: 500_000,
  submission_format: "github",
  methodology: {
    id: "m1",
    original_name: "lab3_metodichka.pdf",
    content_type: "application/pdf",
    size_bytes: 1000,
    page_count: 14,
    sha256: "",
  },
  requirements: [
    { id: "r1", position: 1, text: "В репозитории есть README с инструкцией запуска" },
    { id: "r2", position: 2, text: "Реализованы CRUD-эндпоинты" },
  ],
  open_pool_visible: true,
  open_questions: [{ id: "q1", position: 1, text: "Почему PUT, а не PATCH?" }],
  status: "not_submitted",
  submission: null,
  can_submit: true,
  ...overrides,
});

const stage = (code: Stage["code"], position: number, status: Stage["status"], extra: Partial<Stage> = {}): Stage => ({
  code,
  position,
  status,
  duration_ms: status === "ok" || status === "failed" ? 18_000 : null,
  log_tail: null,
  error_excerpt: null,
  ...extra,
});

const submission = (overrides: Partial<Submission> = {}): Submission => ({
  id: "s1",
  assignment_id: AID,
  status: "deploy_failed",
  attempt: {
    id: "at2",
    number: 2,
    kind: "github",
    submitted_at: "2026-12-12T11:40:00Z",
    comment: null,
    repo_url: "https://github.com/d-alekseev/notes-api",
    commit_sha: "3f2a9c1",
    file: null,
    archive: {
      id: "arch1",
      original_name: "notes-api.zip",
      content_type: "application/zip",
      size_bytes: 2.4 * 1024 * 1024,
      page_count: null,
      sha256: "",
    },
  },
  pipeline: {
    id: "p1",
    number: 1,
    status: "failed",
    started_at: null,
    finished_at: null,
    can_rerun: true,
    stages: [
      stage("clone", 1, "ok"),
      stage("build", 2, "ok"),
      stage("up", 3, "failed", { error_excerpt: "KeyError: 'DATABASE_URL'" }),
    ],
  },
  general_questions: [{ id: "q1", position: 1, text: "Почему PUT, а не PATCH?" }],
  individual_questions: [{ id: "iq1", text: "Почему обновление не покрыто тестами?" }],
  feedback: [],
  grade: null,
  attempts: [
    { number: 1, submitted_at: "2026-12-10T10:00:00Z", status: "graded", grade: 3 },
    { number: 2, submitted_at: "2026-12-12T11:40:00Z", status: "deploy_failed", grade: null },
  ],
  can_resubmit: true,
  ...overrides,
});

const brief = { status: "deploy_failed" as const, submitted_at: "2026-12-12T11:40:00Z", attempt_number: 2 };

describe("StudentAssignmentPage", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  beforeEach(() => {
    searchParams = new URLSearchParams();
    channelHandlers.clear();
  });
  afterEach(() => server?.restore());

  const route =
    (data: { assignment: Assignment; submission?: Submission }, extra?: (req: MockRequest) => ReturnType<typeof reply> | null) =>
    (req: MockRequest) => {
      const custom = extra?.(req);
      if (custom) return custom;
      if (req.url === `/student/assignments/${AID}`) return reply(200, data.assignment);
      if (req.url === `/student/assignments/${AID}/submission` && data.submission) return reply(200, data.submission);
      if (req.url.startsWith(`/student/assignments/${AID}/submission/pipeline/stages/`)) {
        return reply(200, `log of ${req.url.split("/")[7]}`);
      }
      return reply(404);
    };

  it("shows the task before submission (С3)", async () => {
    server = mockHttp(route({ assignment: assignment() }));
    renderWithClient(<StudentAssignmentPage assignmentId={AID} />);

    expect(await screen.findByRole("heading", { level: 1, name: /Лабораторная №3/ })).toBeInTheDocument();
    expect(screen.getByText("Не сдано")).toBeInTheDocument();
    expect(screen.getByText("Методичка · 14 страниц")).toBeInTheDocument();
    expect(screen.getByText("Реализованы CRUD-эндпоинты")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Вопросы от преподавателя" })).toBeInTheDocument();
    expect(screen.getByText("Ссылка на GitHub")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Загрузить работу" })).toHaveAttribute("href", `/student/assignments/${AID}/submit`);
    expect(server.calls.some((c) => c.url.endsWith("/submission"))).toBe(false);
  });

  it("hides questions when the pool is closed and page count is unknown", async () => {
    server = mockHttp(
      route({
        assignment: assignment({
          submission_format: "file",
          open_pool_visible: false,
          open_questions: [],
          methodology: { id: "m1", original_name: "pr2.pdf", content_type: "application/pdf", size_bytes: 1, page_count: null, sha256: "" },
          can_submit: false,
        }),
      }),
    );
    renderWithClient(<StudentAssignmentPage assignmentId={AID} />);

    expect(await screen.findByText("Методичка")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Вопросы от преподавателя" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Загрузить работу" })).toBeDisabled();
    expect(screen.getByText(/Срок сдачи прошёл/)).toBeInTheDocument();
  });

  it("shows a failed pipeline with the failed stage log open (С5 failed)", async () => {
    server = mockHttp(route({ assignment: assignment({ submission: brief, status: "deploy_failed" }), submission: submission() }));
    renderWithClient(<StudentAssignmentPage assignmentId={AID} />);

    expect(await screen.findByText("Не развёрнуто: упал этап «Запуск сервисов на ВМ» · пройдено 2 из 3")).toBeInTheDocument();
    expect(screen.getAllByText("Не развёрнуто").length).toBeGreaterThan(0);
    const up = screen.getByRole("button", { name: /Запуск сервисов на ВМ/ });
    expect(up).toHaveAttribute("aria-expanded", "true");
    expect(await screen.findByText("log of up")).toBeInTheDocument();
    expect(screen.getByText("KeyError: 'DATABASE_URL'")).toBeInTheDocument();
    expect(screen.getByText(/Решение не развернулось/)).toBeInTheDocument();
    expect(screen.getByText("Репозиторий · архив 2,4 МБ")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Загрузить заново" })).toHaveAttribute("href", `/student/assignments/${AID}/submit`);
    // история попыток: больше одной
    const history = screen.getByRole("list", { name: "История попыток" });
    expect(within(history).getAllByRole("listitem")).toHaveLength(2);
    expect(within(history).getByText("3")).toBeInTheDocument();
    expect(screen.getByText("Ещё не выставлена")).toBeInTheDocument();
  });

  it("expands another stage and loads its full log", async () => {
    server = mockHttp(route({ assignment: assignment({ submission: brief }), submission: submission() }));
    const user = userEvent.setup();
    renderWithClient(<StudentAssignmentPage assignmentId={AID} />);

    const clone = await screen.findByRole("button", { name: /Клонирование репозитория/ });
    expect(clone).toHaveAttribute("aria-expanded", "false");
    await user.click(clone);
    expect(clone).toHaveAttribute("aria-expanded", "true");
    expect(await screen.findByText("log of clone")).toBeInTheDocument();
  });

  it("reruns the pipeline", async () => {
    const running = submission({
      status: "deploying",
      pipeline: {
        id: "p2",
        number: 2,
        status: "running",
        started_at: null,
        finished_at: null,
        can_rerun: false,
        stages: [stage("clone", 1, "running"), stage("build", 2, "waiting"), stage("up", 3, "waiting")],
      },
    });
    let rerunDone = false;
    server = mockHttp(
      route({ assignment: assignment({ submission: brief }), submission: submission() }, (req) => {
        if (req.method === "POST" && req.url.endsWith("/pipeline/rerun")) {
          rerunDone = true;
          return reply(202, running);
        }
        if (rerunDone && req.url === `/student/assignments/${AID}/submission`) return reply(200, running);
        return null;
      }),
    );
    const user = userEvent.setup();
    renderWithClient(<StudentAssignmentPage assignmentId={AID} />);

    await user.click(await screen.findByRole("button", { name: "Запустить заново" }));

    expect(await screen.findByText("Идёт сборка · этап 1 из 3")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Запустить заново" })).not.toBeInTheDocument();
    expect(screen.getByText("Выполняется…")).toBeInTheDocument();
    expect(screen.getAllByText("Ожидает")).toHaveLength(2);
    expect(screen.getAllByText("Разворачивается").length).toBeGreaterThan(0);
  });

  it("shows a rerun error", async () => {
    server = mockHttp(
      route({ assignment: assignment({ submission: brief }), submission: submission() }, (req) =>
        req.method === "POST" ? problem(409, "pipeline.rerun.not_allowed") : null,
      ),
    );
    const user = userEvent.setup();
    renderWithClient(<StudentAssignmentPage assignmentId={AID} />);
    const button = await screen.findByRole("button", { name: "Запустить заново" });
    await user.click(button);
    await waitFor(() => expect(button).toBeEnabled());
    expect(server.calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("streams the live log of a running stage from WebSocket", async () => {
    const running = submission({
      status: "deploying",
      pipeline: {
        id: "p2",
        number: 2,
        status: "running",
        started_at: null,
        finished_at: null,
        can_rerun: false,
        stages: [stage("clone", 1, "ok"), stage("build", 2, "running"), stage("up", 3, "waiting")],
      },
    });
    server = mockHttp(route({ assignment: assignment({ submission: brief }), submission: running }));
    const user = userEvent.setup();
    renderWithClient(<StudentAssignmentPage assignmentId={AID} />);

    await user.click(await screen.findByRole("button", { name: /Сборка образа/ }));
    const options = channelHandlers.get("submission:s1");
    expect(options?.invalidate).toBeDefined();
    const emit = (event: WsEvent["event"], data: Record<string, unknown>) =>
      act(() => options?.onEvent?.({ type: "event", channel: "submission:s1", event, data, ts: "" }));
    emit("pipeline.log", { stage: "build", lines: ["$ docker compose build", "[+] Building 12.0s"] });

    expect(await screen.findByText(/\[\+\] Building 12.0s/)).toBeInTheDocument();
    expect(screen.getByText("Идёт сборка · этап 2 из 3")).toBeInTheDocument();
  });

  it("shows a graded file submission with feedback and teacher comment (С5а)", async () => {
    server = mockHttp(
      route({
        assignment: assignment({ submission_format: "file", status: "graded", submission: { ...brief, status: "graded" } }),
        submission: submission({
          status: "graded",
          attempt: {
            id: "at1",
            number: 1,
            kind: "file",
            submitted_at: "2026-12-12T12:10:00Z",
            comment: "Схема в приложении",
            repo_url: null,
            commit_sha: null,
            file: {
              id: "f1",
              original_name: "pr2_alekseev.pdf",
              content_type: "application/pdf",
              size_bytes: 1.2 * 1024 * 1024,
              page_count: 11,
              sha256: "",
            },
            archive: null,
          },
          pipeline: null,
          individual_questions: [],
          feedback: [{ id: "fb1", requirement_text: "Схема в 3НФ", text: "Таблица заказов не нормализована" }],
          grade: { value: 4, comment: "Хорошая работа", graded_at: "2026-12-14T10:00:00Z" },
          attempts: [{ number: 1, submitted_at: "2026-12-12T12:10:00Z", status: "graded", grade: 4 }],
          can_resubmit: true,
        }),
      }),
    );
    const user = userEvent.setup();
    renderWithClient(<StudentAssignmentPage assignmentId={AID} />);

    expect(await screen.findByText("Файл · 1,2 МБ")).toBeInTheDocument();
    expect(screen.queryByText("Сборка и развёртывание на ВМ")).not.toBeInTheDocument();
    expect(screen.getAllByText("Проверено").length).toBeGreaterThan(0);
    expect(screen.getByLabelText("Оценка 4")).toBeInTheDocument();
    expect(screen.getByText("Хорошая работа")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Замечания преподавателя" })).toBeInTheDocument();
    expect(screen.getByText("Таблица заказов не нормализована")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "История попыток" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: "Вопросы по моей работе" }));
    expect(screen.getByText("Преподаватель пока не открыл вопросы по вашей работе.")).toBeInTheDocument();
  });

  it("opens the task of a submitted work with ?view=task", async () => {
    searchParams = new URLSearchParams("view=task");
    server = mockHttp(route({ assignment: assignment({ submission: brief, status: "reviewing" }), submission: submission() }));
    renderWithClient(<StudentAssignmentPage assignmentId={AID} />);

    expect(await screen.findByRole("heading", { name: "Требования" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Загрузить заново" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Назад" })).toHaveAttribute("href", `/student/assignments/${AID}`);
  });
});
