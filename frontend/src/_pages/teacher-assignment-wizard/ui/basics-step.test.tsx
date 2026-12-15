import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { makeDraft, TEACHING_LOAD } from "@/features/assignment-draft/test/fixtures";
import { mockHttp, problem, reply } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { BasicsStep } from "./basics-step";

const router = { push: jest.fn(), replace: jest.fn() };
jest.mock("next/navigation", () => ({ useRouter: () => router }));

const LIMITS = {
  items: [{ kind: "methodology", content_types: ["application/pdf"], extensions: [".pdf", ".docx", ".txt"], max_size_bytes: 1024 }],
};

describe("BasicsStep (wizard step 1)", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  const fill = async (user: ReturnType<typeof userEvent.setup>, deadline = "18.12.2026") => {
    await user.type(screen.getByLabelText("Название"), "Лабораторная №3 · REST API");
    await user.selectOptions(await screen.findByLabelText("Дисциплина"), "d-web");
    await user.selectOptions(screen.getByLabelText("Группа"), "g-ikbo2");
    await user.type(screen.getByLabelText("Дедлайн"), deadline);
  };

  it("validates required fields and the date format without calling the API", async () => {
    server = mockHttp((req) => (req.url === "/teacher/teaching-load" ? reply(200, TEACHING_LOAD) : reply(200, LIMITS)));
    const user = userEvent.setup();
    renderWithClient(<BasicsStep draft={null} />);

    await user.click(screen.getByRole("button", { name: "Далее" }));
    await screen.findByText("Введите название");
    expect(screen.getAllByRole("alert").map((a) => a.textContent)).toEqual(
      expect.arrayContaining(["Введите название", "Выберите дисциплину", "Выберите группу", "Укажите дедлайн"]),
    );
    expect(screen.getByLabelText("Название")).toHaveAttribute("aria-invalid", "true");

    await user.type(screen.getByLabelText("Дедлайн"), "31.02.2026");
    await user.click(screen.getByRole("button", { name: "Далее" }));
    expect(await screen.findByText("Дата в формате ДД.ММ.ГГГГ")).toBeInTheDocument();
    expect(server.calls.filter((c) => c.method === "POST")).toHaveLength(0);
  });

  it("creates the assignment on «Далее» and opens step 2", async () => {
    server = mockHttp((req) => {
      if (req.url === "/teacher/teaching-load") return reply(200, TEACHING_LOAD);
      if (req.url === "/files/limits") return reply(200, LIMITS);
      if (req.method === "POST" && req.url === "/teacher/assignments") return reply(201, makeDraft({ assignment_id: "new-1" }));
      return reply(404);
    });
    const user = userEvent.setup();
    renderWithClient(<BasicsStep draft={null} />);

    await fill(user);
    await user.click(screen.getByRole("button", { name: /^Файл/ }));
    await user.click(screen.getByRole("radio", { name: /Автоматическая ограниченная/ }));
    await user.click(screen.getByRole("button", { name: "Далее" }));

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/teacher/assignments/new?step=2&id=new-1"));
    const create = server.calls.find((c) => c.method === "POST");
    expect(create?.data).toEqual({
      title: "Лабораторная №3 · REST API",
      discipline_id: "d-web",
      group_id: "g-ikbo2",
      deadline_date: "2026-12-18",
      submission_format: "file",
      feedback_mode: "auto",
      methodology_file_id: null,
      template_file_id: null,
    });
  });

  it("offers a ZIP project format with an optional starter code", async () => {
    server = mockHttp((req) => {
      if (req.url === "/teacher/teaching-load") return reply(200, TEACHING_LOAD);
      if (req.url === "/files/limits") return reply(200, LIMITS);
      return reply(404);
    });
    const user = userEvent.setup();
    renderWithClient(<BasicsStep draft={null} />);
    expect(screen.queryByRole("button", { name: /Загрузить стартовый код/ })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Файл/ }));
    expect(screen.queryByRole("button", { name: /Загрузить стартовый код/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /ZIP-архив проекта/ }));
    expect(screen.getByRole("button", { name: /ZIP-архив проекта/ })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: /Загрузить стартовый код/ })).toBeInTheDocument();
  });

  it("shows server field errors next to the fields", async () => {
    server = mockHttp((req) => {
      if (req.url === "/teacher/teaching-load") return reply(200, TEACHING_LOAD);
      if (req.url === "/files/limits") return reply(200, LIMITS);
      return problem(422, "assignment.deadline.past", {
        errors: [{ field: "body.deadline_date", message: "Дедлайн должен быть в будущем", code: "past" }],
      });
    });
    const user = userEvent.setup();
    renderWithClient(<BasicsStep draft={null} />);

    await fill(user, "01.01.2020");
    await user.click(screen.getByRole("button", { name: "Далее" }));

    expect(await screen.findByText("Дедлайн должен быть в будущем")).toBeInTheDocument();
    expect(screen.getByLabelText("Дедлайн")).toHaveAttribute("aria-invalid", "true");
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("rejects a methodology file that does not match the limits", async () => {
    server = mockHttp((req) => (req.url === "/teacher/teaching-load" ? reply(200, TEACHING_LOAD) : reply(200, LIMITS)));
    const user = userEvent.setup({ applyAccept: false });
    renderWithClient(<BasicsStep draft={null} />);
    await screen.findByText("Загрузить методичку");
    await waitFor(() => expect(server!.calls.some((c) => c.url === "/files/limits")).toBe(true));

    await user.upload(screen.getByTestId("methodology-input"), new File(["x"], "notes.png", { type: "image/png" }));
    expect(await screen.findByText("Подходят файлы PDF, DOCX, TXT")).toBeInTheDocument();
    expect(server.calls.some((c) => c.url === "/files")).toBe(false);
  });

  it("cancel deletes the unpublished draft and returns to the list", async () => {
    server = mockHttp((req) => {
      if (req.method === "DELETE") return reply(204);
      if (req.url === "/teacher/teaching-load") return reply(200, TEACHING_LOAD);
      return reply(200, LIMITS);
    });
    const user = userEvent.setup();
    renderWithClient(<BasicsStep draft={makeDraft()} />);

    expect(screen.getByLabelText("Название")).toHaveValue("Лабораторная №3 · REST API сервиса заметок");
    expect(screen.getByLabelText("Дедлайн")).toHaveValue("18.12.2026");
    await user.click(screen.getByRole("button", { name: "Отмена" }));

    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/teacher"));
    expect(server.calls).toContainEqual(expect.objectContaining({ method: "DELETE", url: "/teacher/assignments/a1" }));
  });
});
