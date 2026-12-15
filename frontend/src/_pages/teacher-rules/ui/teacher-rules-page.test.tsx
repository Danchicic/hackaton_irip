import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { mockHttp, reply } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { TeacherRulesPage } from "./teacher-rules-page";

jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));

const load = {
  semester: null,
  disciplines: [
    { id: "d1", name: "Разработка API", groups: [] },
    { id: "d2", name: "Контрольная дисциплина", groups: [] },
  ],
};

describe("TeacherRulesPage", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("lists, adds, edits and deletes rules of the selected discipline only", async () => {
    const user = userEvent.setup();
    const rules: Record<string, { id: string; discipline_id: string; teacher_id: string; text: string; source_ref: null }[]> = {
      d1: [{ id: "m1", discipline_id: "d1", teacher_id: "t1", text: "Не отдавать хеш пароля", source_ref: null }],
      d2: [],
    };
    server = mockHttp((req) => {
      if (req.url === "/teacher/teaching-load") return reply(200, load);
      if (req.url === "/teacher/profile/preferences") return reply(200, { items: [] });
      const discipline = (req.params as { discipline_id?: string } | undefined)?.discipline_id;
      if (req.method === "GET" && req.url === "/teacher/memory") return reply(200, { items: rules[discipline!] });
      if (req.method === "POST" && req.url === "/teacher/memory") {
        const body = req.data as { discipline_id: string; text: string };
        const rule = { id: "m2", discipline_id: body.discipline_id, teacher_id: "t1", text: body.text, source_ref: null };
        rules[body.discipline_id].push(rule);
        return reply(201, rule);
      }
      if (req.method === "PATCH" && req.url === "/teacher/memory/m1") {
        const body = req.data as { text: string };
        rules.d1[0].text = body.text;
        return reply(200, rules.d1[0]);
      }
      if (req.method === "DELETE" && req.url === "/teacher/memory/m1") {
        rules.d1 = rules.d1.filter((r) => r.id !== "m1");
        return reply(204);
      }
      return reply(404);
    });
    renderWithClient(<TeacherRulesPage />);

    expect(await screen.findByText("Не отдавать хеш пароля")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Изменить правило 1" }));
    const field = screen.getByRole("textbox", { name: "Текст правила" });
    await user.clear(field);
    await user.type(field, "Ответы API не содержат пароль или его хеш");
    await user.click(screen.getByRole("button", { name: "Сохранить" }));
    expect(await screen.findByText("Ответы API не содержат пароль или его хеш")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Добавить правило" }));
    await user.type(screen.getByRole("textbox", { name: "Текст правила" }), "Логин возвращает 401 при неверном пароле");
    await user.click(screen.getByRole("button", { name: "Добавить" }));
    expect(await screen.findByText("Логин возвращает 401 при неверном пароле")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Удалить правило 1" }));
    expect(await screen.findByRole("button", { name: "Удалить правило 1" })).toBeInTheDocument();
    expect(screen.queryByText("Ответы API не содержат пароль или его хеш")).not.toBeInTheDocument();

    await user.selectOptions(screen.getByRole("combobox", { name: "Дисциплина" }), "d2");
    expect(await screen.findByText("Правил пока нет")).toBeInTheDocument();
    const list = screen.getByRole("heading", { name: "Правила" }).closest("section")!;
    expect(within(list).queryByText("Логин возвращает 401 при неверном пароле")).not.toBeInTheDocument();
    expect(server.calls.filter((c) => c.method === "POST").map((c) => (c.data as { discipline_id: string }).discipline_id)).toEqual(["d1"]);
  });

  it("shows inferred preferences with scope and basis, corrects and deletes them from the profile", async () => {
    const user = userEvent.setup();
    let preferences = [
      {
        id: "p1",
        scope: "general",
        discipline_id: null,
        discipline_name: null,
        kind: "verification",
        statement: "Проверять сохранность исходного состояния после отказа",
        applies_when: "Операция может быть отклонена",
        action: "Сравнить состояние до и после",
        state: "active",
        state_reason: null,
        version: 3,
        edited_by_teacher: false,
        updated_at: "2026-12-15T10:00:00Z",
        basis: [
          { assignment_id: "a1", assignment_title: "Регистрация", discipline_name: "Разработка API", version_number: 1 },
          { assignment_id: "a2", assignment_title: "Бронирование", discipline_name: "Разработка API", version_number: 1 },
        ],
      },
    ];
    server = mockHttp((req) => {
      if (req.url === "/teacher/teaching-load") return reply(200, load);
      if (req.method === "GET" && req.url === "/teacher/memory") return reply(200, { items: [] });
      if (req.method === "GET" && req.url === "/teacher/profile/preferences") return reply(200, { items: preferences });
      if (req.method === "PATCH" && req.url === "/teacher/profile/preferences/p1") {
        const body = req.data as { statement: string; action: string };
        preferences = [{ ...preferences[0], ...body, edited_by_teacher: true, version: 4 }];
        return reply(200, preferences[0]);
      }
      if (req.method === "DELETE" && req.url === "/teacher/profile/preferences/p1") {
        preferences = [];
        return reply(204);
      }
      return reply(404);
    });
    renderWithClient(<TeacherRulesPage />);

    const card = (await screen.findByRole("heading", { name: "Что ИИ заметил в ваших заданиях" })).closest("section")!;
    expect(await within(card).findByText("Проверять сохранность исходного состояния после отказа")).toBeInTheDocument();
    expect(within(card).getByText("Учитывается")).toBeInTheDocument();
    expect(within(card).getByText("Во всех ваших дисциплинах")).toBeInTheDocument();
    expect(within(card).getByText("Основание: 2 задания — «Регистрация», «Бронирование»")).toBeInTheDocument();

    await user.click(within(card).getByRole("button", { name: /^Исправить вывод/ }));
    const action = within(card).getByRole("textbox", { name: "Как это меняет новый черновик" });
    await user.clear(action);
    await user.type(action, "Сравнить список до и после");
    await user.click(within(card).getByRole("button", { name: "Сохранить" }));
    expect(await within(card).findByText(/В черновике: Сравнить список до и после/)).toBeInTheDocument();
    expect(within(card).getByText("· исправлено вами")).toBeInTheDocument();

    await user.click(within(card).getByRole("button", { name: /^Удалить вывод/ }));
    expect(screen.getByText(/не восстановит его по прошлым заданиям/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Удалить из профиля" }));
    expect(await within(card).findByText("Пока ничего не замечено")).toBeInTheDocument();
    expect(server.calls.some((c) => c.method === "DELETE" && c.url === "/teacher/profile/preferences/p1")).toBe(true);
  });
});
