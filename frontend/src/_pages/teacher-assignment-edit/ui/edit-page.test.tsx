import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { makeDraft, TEACHING_LOAD } from "@/features/assignment-draft/test/fixtures";
import { queryKeys } from "@/shared/api";
import { installDomPolyfills } from "@/shared/lib/test/dom-polyfills";
import { mockHttp, problem, reply } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { TeacherAssignmentEditPage } from "./edit-page";

const router = { push: jest.fn(), replace: jest.fn() };
jest.mock("next/navigation", () => ({ useRouter: () => router }));
// события чата в тесте не нужны: сокет не открываем
jest.mock("@/shared/ws", () => ({ ...jest.requireActual("@/shared/ws"), useChannel: jest.fn() }));

const LIMITS = { items: [] };
const DRAFT = makeDraft({
  is_published: true,
  version_number: 2,
  locked_fields: ["discipline_id", "group_id", "submission_format"],
  methodology: {
    id: "f1",
    original_name: "lab3_metodichka.pdf",
    content_type: "application/pdf",
    size_bytes: 1000,
    page_count: 14,
    sha256: "",
  },
});

function backend(save = () => reply(200, { assignment_id: "a1", published: null, draft: null })) {
  return mockHttp((r) => {
    if (r.url === "/teacher/teaching-load") return reply(200, TEACHING_LOAD);
    if (r.url === "/files/limits") return reply(200, LIMITS);
    if (r.url === "/teacher/assignments/a1/draft") {
      if (r.method === "POST") return reply(200, DRAFT);
      if (r.method === "PUT") return save();
      if (r.method === "DELETE") return reply(204);
    }
    return reply(404);
  });
}

beforeAll(installDomPolyfills);

describe("TeacherAssignmentEditPage (screen 6а)", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("opens the edit draft with POST and locks fields that have submissions", async () => {
    server = backend();
    renderWithClient(<TeacherAssignmentEditPage id="a1" />);

    expect(await screen.findByDisplayValue("Лабораторная №3 · REST API сервиса заметок")).toBeInTheDocument();
    expect(server.calls[0]).toMatchObject({ method: "POST", url: "/teacher/assignments/a1/draft" });
    expect(screen.getByLabelText("Дисциплина")).toBeDisabled();
    expect(screen.getByLabelText("Группа")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Ссылка на GitHub" })).toBeDisabled();
    expect(screen.getByLabelText("Дедлайн")).toBeEnabled();
    expect(screen.getByText("lab3_metodichka.pdf")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Лабораторная №3" })).toHaveAttribute("href", "/teacher/assignments/a1");
  });

  it("validates, then replaces and publishes the draft in one PUT", async () => {
    server = backend();
    const user = userEvent.setup();
    renderWithClient(<TeacherAssignmentEditPage id="a1" />);
    await screen.findByDisplayValue("Лабораторная №3 · REST API сервиса заметок");

    await user.click(screen.getByRole("button", { name: "Добавить требование" }));
    await user.click(screen.getByRole("button", { name: "Сохранить изменения" }));
    expect(await screen.findByText("Введите формулировку")).toBeInTheDocument();
    expect(server.calls.some((c) => c.method === "PUT")).toBe(false);

    await user.type(screen.getByLabelText("Требование 4"), "Все эндпоинты описаны в OpenAPI");
    await user.click(screen.getByRole("button", { name: "Удалить: требование 1" }));
    await user.click(screen.getByRole("button", { name: "Удалить закрытый вопрос 1" }));
    await user.click(screen.getByRole("switch", { name: "Показывать студентам открытый пул вопросов" }));
    const deadline = screen.getByLabelText("Дедлайн");
    await user.clear(deadline);
    await user.type(deadline, "25.12.2026");
    await user.click(screen.getByRole("button", { name: "Сохранить изменения" }));

    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/teacher/assignments/a1"));
    const put = server.calls.find((c) => c.method === "PUT");
    expect(put?.data).toMatchObject({
      title: "Лабораторная №3 · REST API сервиса заметок",
      discipline_id: "d-web",
      group_id: "g-ikbo",
      deadline_date: "2026-12-25",
      submission_format: "github",
      methodology_file_id: "f1",
      open_pool_visible: false,
      publish: true,
      requirements: [
        { id: "r2", text: "Реализованы CRUD-эндпоинты для сущности «Заметка»", check_hint: null },
        { id: "r3", text: "Покрытие тестами не ниже 70 %", check_hint: null },
        { id: null, text: "Все эндпоинты описаны в OpenAPI", check_hint: null },
      ],
      questions: [{ id: "q1", kind: "open", text: "Почему для обновления заметки выбран PUT, а не PATCH?" }],
    });
  });

  it("shows server errors next to the fields", async () => {
    server = backend(() =>
      problem(422, "validation.failed", {
        errors: [{ field: "body.requirements.1.text", message: "Слишком общая формулировка", code: "invalid" }],
      }),
    );
    const user = userEvent.setup();
    renderWithClient(<TeacherAssignmentEditPage id="a1" />);
    await screen.findByDisplayValue("Лабораторная №3 · REST API сервиса заметок");

    await user.click(screen.getByRole("button", { name: "Сохранить изменения" }));
    expect(await screen.findByText("Слишком общая формулировка")).toBeInTheDocument();
    expect(screen.getByLabelText("Требование 2")).toHaveAttribute("aria-invalid", "true");
    expect(router.push).not.toHaveBeenCalled();
  });

  it("adds questions that the agent generated into the draft", async () => {
    server = backend();
    const { queryClient } = renderWithClient(<TeacherAssignmentEditPage id="a1" />);
    await screen.findByDisplayValue("Лабораторная №3 · REST API сервиса заметок");

    act(() => {
      queryClient.setQueryData(queryKeys.teacher.assignmentDraft("a1"), {
        ...DRAFT,
        questions: [
          ...DRAFT.questions,
          { id: "q9", kind: "open", position: 3, text: "Как устроены миграции?", options: null, correct_option: null, reference_answer: null },
        ],
      });
    });
    expect(await screen.findByDisplayValue("Как устроены миграции?")).toBeInTheDocument();
    expect(screen.getByLabelText("Вопрос 2")).toHaveValue("Как устроены миграции?");
  });

  it("cancel discards the edit draft", async () => {
    server = backend();
    const user = userEvent.setup();
    renderWithClient(<TeacherAssignmentEditPage id="a1" />);
    await screen.findByDisplayValue("Лабораторная №3 · REST API сервиса заметок");

    await user.click(screen.getByRole("button", { name: "Отмена" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/teacher/assignments/a1"));
    expect(server.calls).toContainEqual(expect.objectContaining({ method: "DELETE", url: "/teacher/assignments/a1/draft" }));
  });
});
