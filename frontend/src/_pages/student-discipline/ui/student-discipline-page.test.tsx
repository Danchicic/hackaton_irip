import { screen, within } from "@testing-library/react";

import { mockHttp, reply } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { StudentDisciplinePage } from "./student-discipline-page";

describe("StudentDisciplinePage (С2)", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("lists assignments with deadline, status, pipeline and grade", async () => {
    server = mockHttp(() =>
      reply(200, {
        discipline: { id: "d1", name: "Веб-разработка" },
        teacher: { id: "t1", full_name: "Тестова Анна Сергеевна", short_name: "Анна Сергеевна" },
        group: { id: "g1", name: "ИКБО-01-23" },
        items: [
          {
            id: "a3",
            title: "Лабораторная №3 · REST API сервиса заметок",
            deadline_at: "2026-12-18T20:59:59Z",
            deadline_date: "2026-12-18",
            submission_format: "github",
            status: "not_submitted",
            pipeline_status: null,
            grade: null,
          },
          {
            id: "a1",
            title: "Лабораторная №1 · Git и рабочее окружение",
            deadline_at: "2026-10-30T20:59:59Z",
            deadline_date: "2026-10-30",
            submission_format: "github",
            status: "graded",
            pipeline_status: "succeeded",
            grade: 5,
          },
        ],
      }),
    );
    renderWithClient(<StudentDisciplinePage disciplineId="d1" />);

    expect(await screen.findByRole("heading", { level: 1, name: "Веб-разработка" })).toBeInTheDocument();
    expect(screen.getByText("Преподаватель: Анна Сергеевна · группа ИКБО-01-23")).toBeInTheDocument();
    const rows = screen.getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[1]).getByText("Не сдано")).toBeInTheDocument();
    expect(within(rows[1]).getByText("18 декабря")).toBeInTheDocument();
    expect(within(rows[2]).getByText("Проверено")).toBeInTheDocument();
    expect(within(rows[2]).getByText("Успешно")).toBeInTheDocument();
    expect(within(rows[2]).getByText("5")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Лабораторная №3/ })).toHaveAttribute("href", "/student/assignments/a3");
    expect(screen.getByRole("link", { name: "Назад" })).toHaveAttribute("href", "/student");
  });
});
