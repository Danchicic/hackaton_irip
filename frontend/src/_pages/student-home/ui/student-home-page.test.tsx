import { screen } from "@testing-library/react";

import { mockHttp, reply } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { StudentHomePage } from "./student-home-page";

const teacher = (short_name: string) => ({ id: short_name, full_name: short_name, short_name });

describe("StudentHomePage (С1)", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("shows discipline cards with pending and «Всё сдано» states", async () => {
    server = mockHttp(() =>
      reply(200, {
        items: [
          {
            id: "d1",
            name: "Веб-разработка",
            teacher: teacher("Анна Сергеевна"),
            pending_count: 1,
            total_count: 3,
            nearest_deadline_at: "2026-12-18T20:59:59Z",
            all_submitted: false,
          },
          {
            id: "d2",
            name: "Операционные системы",
            teacher: teacher("Иван Петрович"),
            pending_count: 0,
            total_count: 4,
            nearest_deadline_at: null,
            all_submitted: true,
          },
          {
            id: "d3",
            name: "Базы данных",
            teacher: teacher("Ольга Викторовна"),
            pending_count: 2,
            total_count: 2,
            nearest_deadline_at: "2026-12-22T20:59:59Z",
            all_submitted: false,
          },
        ],
      }),
    );
    renderWithClient(<StudentHomePage />);

    expect(await screen.findByText("1 работа ждёт сдачи")).toBeInTheDocument();
    expect(screen.getByText("3 работы · дедлайн 18 декабря")).toBeInTheDocument();
    expect(screen.getByText("Всё сдано")).toBeInTheDocument();
    expect(screen.getByText("4 работы")).toBeInTheDocument();
    expect(screen.getByText("2 работы ждут сдачи")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Веб-разработка/ })).toHaveAttribute("href", "/student/disciplines/d1");
    expect(screen.getByText("Преподаватель: Анна Сергеевна")).toBeInTheDocument();
  });

  it("shows an empty state", async () => {
    server = mockHttp(() => reply(200, { items: [] }));
    renderWithClient(<StudentHomePage />);
    expect(await screen.findByText("Предметов пока нет")).toBeInTheDocument();
  });

  it("shows an error with retry", async () => {
    server = mockHttp(() => reply(503));
    renderWithClient(<StudentHomePage />);
    expect(await screen.findByRole("button", { name: "Повторить" })).toBeInTheDocument();
  });
});
