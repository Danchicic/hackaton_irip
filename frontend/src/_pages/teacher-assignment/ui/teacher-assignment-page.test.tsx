import { screen, within } from "@testing-library/react";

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
  counters: { submitted: 2, total_students: 3, awaiting_grade: 1, graded: 1 },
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
      if (req.url === `/teacher/assignments/${AID}/submissions`)
        return reply(200, {
          total: 3,
          items: [
            row("Алексеев Дмитрий", {}),
            row("Власов Игорь", { similarity_percent: 61, similarity_level: "high", requirements_passed: 6, grade: 5 }),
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
    expect(within(alekseev).getByRole("link", { name: /Оценить/ })).toHaveAttribute("href", "/teacher/submissions/sub-Алексеев Дмитрий");

    const vlasov = screen.getByRole("link", { name: "Власов Игорь" }).closest("tr")!;
    expect(within(vlasov).getByText("61 %")).toHaveAttribute("data-variant", "danger");
    expect(within(vlasov).getByText("5")).toBeInTheDocument();

    const ershova = screen.getByText("Ершова Полина").closest("tr")!;
    expect(within(ershova).getByText("Не сдано")).toBeInTheDocument();
    expect(within(ershova).queryByRole("link")).toBeNull();
  });
});
