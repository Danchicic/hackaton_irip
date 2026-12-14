import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { installDomPolyfills } from "@/shared/lib/test/dom-polyfills";
import { mockHttp, reply, type MockRequest } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { TeacherHomePage } from "./teacher-home-page";

beforeAll(installDomPolyfills);

const semester = { id: "s1", name: "Осенний семестр", starts_on: "2026-09-01", ends_on: "2026-12-31" };
const row = (id: string, title: string, status: "open" | "reviewing" | "done", group = "ИКБО-01-23") => ({
  id,
  title,
  group: { id: `g-${group}`, name: group },
  discipline: { id: "d1", name: "Веб-разработка" },
  created_at: "2026-12-01T09:00:00Z",
  deadline_at: "2026-12-18T20:59:59Z",
  deadline_date: "2026-12-18",
  submitted_count: 18,
  total_students: 24,
  status,
});
const ROWS = [
  row("a1", "Лабораторная №3 · REST API сервиса заметок", "open"),
  row("a2", "Лабораторная №2 · Вёрстка и адаптивность", "reviewing"),
  row("a3", "Курсовой проект · Этап 1", "open", "УЭБО-01-23"),
];
const FILTERS = {
  statuses: [
    { value: "open", label: "Идёт приём" },
    { value: "reviewing", label: "На проверке" },
    { value: "done", label: "Проверено" },
  ],
  disciplines: [{ id: "d1", name: "Веб-разработка" }],
  institutes: [
    {
      id: "i1",
      code: "ИИТ",
      name: "Институт информационных технологий",
      courses: [{ id: "c4", number: 4, groups: [{ id: "g-ИКБО-01-23", name: "ИКБО-01-23" }] }],
    },
  ],
};

type Params = { q?: string; status?: string; limit?: number; sort?: string; order?: string; group_id?: string[] };

/** Сервер-заглушка: фильтрует строки как backend (поиск по названию, статус, группа). */
function backend(onRequest?: (req: MockRequest) => void) {
  const rows = [...ROWS];
  return mockHttp((req) => {
    onRequest?.(req);
    if (req.url === "/teacher/filters") return reply(200, FILTERS);
    if (req.method === "DELETE") {
      const id = req.url.split("/").pop();
      rows.splice(rows.findIndex((r) => r.id === id), 1);
      return reply(204);
    }
    if (req.url === "/teacher/assignments") {
      const p = (req.params ?? {}) as Params;
      const found = rows
        .filter((r) => !p.q || r.title.toLowerCase().includes(p.q.toLowerCase()))
        .filter((r) => !p.status || r.status === p.status)
        .filter((r) => !p.group_id || p.group_id.includes(r.group.id));
      return reply(200, { items: p.limit === 0 ? [] : found, total: found.length, semester });
    }
    return reply(404);
  });
}

const listCalls = (calls: MockRequest[]) =>
  calls.filter((c) => c.url === "/teacher/assignments").map((c) => (c.params ?? {}) as Params);

describe("TeacherHomePage", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("shows the semester line and the table of assignments", async () => {
    server = backend();
    renderWithClient(<TeacherHomePage />);

    expect(await screen.findByText("Осенний семестр · 3 работы")).toBeInTheDocument();
    const table = await screen.findByRole("table");
    expect(within(table).getByRole("link", { name: ROWS[0].title })).toHaveAttribute("href", "/teacher/assignments/a1");
    expect(within(table).getAllByText("Идёт приём")).toHaveLength(2);
    expect(within(table).getByText("На проверке")).toBeInTheDocument();
    expect(within(table).getAllByText("18 из 24")).toHaveLength(3);
  });

  it("searches on the server and shows an empty state when nothing matches", async () => {
    server = backend();
    const user = userEvent.setup();
    renderWithClient(<TeacherHomePage />);
    await screen.findByRole("table");

    await user.type(screen.getByRole("searchbox", { name: "Поиск по работам" }), "курсовой");
    await waitFor(() => expect(screen.queryByText(ROWS[0].title)).not.toBeInTheDocument());
    expect(screen.getByText(ROWS[2].title)).toBeInTheDocument();
    expect(listCalls(server.calls).some((p) => p.q === "курсовой")).toBe(true);

    await user.clear(screen.getByRole("searchbox", { name: "Поиск по работам" }));
    await user.type(screen.getByRole("searchbox", { name: "Поиск по работам" }), "нет такой");
    expect(await screen.findByText("Ничего не найдено")).toBeInTheDocument();
  });

  it("sorts by a column on the server and reflects it in aria-sort", async () => {
    server = backend();
    const user = userEvent.setup();
    renderWithClient(<TeacherHomePage />);
    await screen.findByRole("table");

    await user.click(screen.getByRole("button", { name: "Дедлайн" }));
    await waitFor(() =>
      expect(listCalls(server!.calls)).toContainEqual(expect.objectContaining({ sort: "deadline", order: "asc" })),
    );
    expect(screen.getByRole("columnheader", { name: "Дедлайн" })).toHaveAttribute("aria-sort", "ascending");

    await user.click(screen.getByRole("button", { name: "Дедлайн" }));
    await waitFor(() =>
      expect(listCalls(server!.calls)).toContainEqual(expect.objectContaining({ sort: "deadline", order: "desc" })),
    );
    expect(screen.getByRole("columnheader", { name: "Дедлайн" })).toHaveAttribute("aria-sort", "descending");
  });

  it("counts matching works with limit=0 and applies filters by «Показать»", async () => {
    server = backend();
    const user = userEvent.setup();
    renderWithClient(<TeacherHomePage />);
    await screen.findByRole("table");

    await user.click(screen.getByRole("button", { name: "Фильтры" }));
    const panel = await screen.findByRole("dialog", { name: "Фильтры" });
    expect(await within(panel).findByRole("button", { name: "Показать: 3 работы" })).toBeInTheDocument();

    await user.selectOptions(within(panel).getByLabelText("Статус"), "reviewing");
    expect(await within(panel).findByRole("button", { name: "Показать: 1 работа" })).toBeInTheDocument();
    expect(listCalls(server.calls)).toContainEqual(expect.objectContaining({ status: "reviewing", limit: 0 }));
    // таблица до применения не меняется
    expect(screen.getByText(ROWS[0].title)).toBeInTheDocument();

    await user.click(within(panel).getByRole("button", { name: "Показать: 1 работа" }));
    await waitFor(() => expect(screen.queryByText(ROWS[0].title)).not.toBeInTheDocument());
    expect(screen.getByText(ROWS[1].title)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Фильтры, выбрано: 1" })).toBeInTheDocument();
  });

  it("filters by a group from the institute tree and resets", async () => {
    server = backend();
    const user = userEvent.setup();
    renderWithClient(<TeacherHomePage />);
    await screen.findByRole("table");

    await user.click(screen.getByRole("button", { name: "Фильтры" }));
    const panel = await screen.findByRole("dialog", { name: "Фильтры" });
    await user.click(await within(panel).findByRole("button", { name: "Развернуть: 4 курс" }));
    await user.click(within(panel).getByRole("checkbox", { name: "ИКБО-01-23" }));
    expect(within(panel).getByRole("checkbox", { name: "ИИТ" })).toBeChecked();
    expect(await within(panel).findByRole("button", { name: "Показать: 2 работы" })).toBeInTheDocument();
    expect(listCalls(server.calls)).toContainEqual(
      expect.objectContaining({ group_id: ["g-ИКБО-01-23"], limit: 0 }),
    );

    await user.click(within(panel).getByRole("button", { name: "Сбросить" }));
    expect(within(panel).getByRole("checkbox", { name: "ИКБО-01-23" })).not.toBeChecked();
    expect(await within(panel).findByRole("button", { name: "Показать: 3 работы" })).toBeInTheDocument();
  });

  it("deletes a work from the actions menu after confirmation", async () => {
    server = backend();
    const user = userEvent.setup();
    renderWithClient(<TeacherHomePage />);
    await screen.findByRole("table");

    await user.click(screen.getByRole("button", { name: `Действия: ${ROWS[2].title}` }));
    expect(await screen.findByRole("menuitem", { name: "Изменить" })).toHaveAttribute(
      "href",
      "/teacher/assignments/a3/edit",
    );
    await user.click(screen.getByRole("menuitem", { name: "Удалить" }));
    const dialog = await screen.findByRole("dialog", { name: "Удалить работу?" });
    await user.click(within(dialog).getByRole("button", { name: "Удалить" }));

    await waitFor(() => expect(screen.queryByText(ROWS[2].title)).not.toBeInTheDocument());
    expect(server.calls).toContainEqual(expect.objectContaining({ method: "DELETE", url: "/teacher/assignments/a3" }));
  });
});
