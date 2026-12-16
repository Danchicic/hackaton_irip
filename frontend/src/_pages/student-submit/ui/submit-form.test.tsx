import { AxiosError } from "axios";
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { ApiSchema } from "@/shared/api";
import { mockHttp, problem, reply, type MockRequest } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { SubmitForm } from "./submit-form";

const push = jest.fn();
jest.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

const ASSIGNMENT_ID = "0193a000-0000-7000-8000-000000000003";

const assignment = (format: "github" | "file", overrides: Partial<ApiSchema<"StudentAssignment">> = {}) =>
  ({
    id: ASSIGNMENT_ID,
    title: "Лабораторная №3 · REST API сервиса заметок",
    discipline: { id: "d1", name: "Веб-разработка" },
    teacher: { id: "t1", full_name: "Тестова Анна Сергеевна", short_name: "Анна Сергеевна" },
    deadline_at: "2026-12-18T20:59:59Z",
    deadline_date: "2026-12-18",
    seconds_left: 500_000,
    submission_format: format,
    methodology: null,
    requirements: [],
    open_pool_visible: false,
    open_questions: [],
    status: "not_submitted",
    submission: null,
    can_submit: true,
    ...overrides,
  }) satisfies ApiSchema<"StudentAssignment">;

const submission = { id: "s1", status: "deploying" };

const limits = {
  items: [
    {
      kind: "submission",
      content_types: ["application/pdf", "text/plain"],
      extensions: [".pdf", ".docx", ".txt"],
      max_size_bytes: 20 * 1024 * 1024,
    },
  ],
};

describe("SubmitForm · GitHub (С4)", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("validates the link before calling the API", async () => {
    server = mockHttp(() => reply(500));
    const user = userEvent.setup();
    renderWithClient(<SubmitForm assignment={assignment("github")} />);

    await user.click(screen.getByRole("button", { name: "Отправить на проверку" }));
    expect(await screen.findByText("Вставьте ссылку на репозиторий GitHub")).toBeInTheDocument();
    expect(screen.getByLabelText("Ссылка на репозиторий GitHub")).toHaveAttribute("aria-invalid", "true");

    await user.type(screen.getByLabelText("Ссылка на репозиторий GitHub"), "https://gitlab.com/me/notes");
    await user.click(screen.getByRole("button", { name: "Отправить на проверку" }));
    expect(await screen.findByText(/Нужна ссылка на репозиторий github.com/)).toBeInTheDocument();
    expect(server.calls).toHaveLength(0);
  });

  it("shows the server error next to the field when the repository is private", async () => {
    server = mockHttp(() =>
      problem(422, "submission.repo_not_public", {
        errors: [{ field: "repo_url", message: "Репозиторий не найден или закрыт", code: "not_public" }],
      }),
    );
    const user = userEvent.setup();
    renderWithClient(<SubmitForm assignment={assignment("github")} />);

    await user.type(screen.getByLabelText("Ссылка на репозиторий GitHub"), "https://github.com/d-alekseev/secret");
    await user.click(screen.getByRole("button", { name: "Отправить на проверку" }));

    expect(await screen.findByText("Репозиторий не найден или закрыт")).toBeInTheDocument();
    expect(screen.getByLabelText("Ссылка на репозиторий GitHub")).toHaveAttribute("aria-invalid", "true");
  });

  it("shows a deadline error as an alert", async () => {
    server = mockHttp(() => problem(409, "submission.deadline_passed", { detail: "Срок сдачи прошёл" }));
    const user = userEvent.setup();
    renderWithClient(<SubmitForm assignment={assignment("github")} />);

    await user.type(screen.getByLabelText("Ссылка на репозиторий GitHub"), "https://github.com/d-alekseev/notes-api");
    await user.click(screen.getByRole("button", { name: "Отправить на проверку" }));

    expect(await screen.findByText(/Попросите преподавателя продлить дедлайн/)).toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();
  });

  it("submits the link with a comment and opens the assignment", async () => {
    server = mockHttp(() => reply(201, submission));
    const user = userEvent.setup();
    renderWithClient(<SubmitForm assignment={assignment("github")} />);

    await user.type(screen.getByLabelText("Ссылка на репозиторий GitHub"), "  https://github.com/d-alekseev/notes-api ");
    await user.type(screen.getByLabelText(/Комментарий преподавателю/), "Сделал миграции");
    await user.click(screen.getByRole("button", { name: "Отправить на проверку" }));

    await waitFor(() => expect(push).toHaveBeenCalledWith(`/student/assignments/${ASSIGNMENT_ID}`));
    expect(server.calls[0]).toMatchObject({
      method: "POST",
      url: `/student/assignments/${ASSIGNMENT_ID}/submissions`,
      data: { repo_url: "https://github.com/d-alekseev/notes-api", comment: "Сделал миграции" },
    });
  });

  it("sends one request on a fast double click", async () => {
    let release: (value: ReturnType<typeof reply>) => void = () => undefined;
    server = mockHttp(() => new Promise((resolve) => (release = resolve)));
    const user = userEvent.setup();
    renderWithClient(<SubmitForm assignment={assignment("github")} />);

    await user.type(screen.getByLabelText("Ссылка на репозиторий GitHub"), "https://github.com/d-alekseev/notes-api");
    const button = screen.getByRole("button", { name: "Отправить на проверку" });
    // two clicks in one task: React has no chance to re-render a disabled button in between
    await act(async () => {
      fireEvent.click(button);
      fireEvent.click(button);
    });
    await waitFor(() => expect(button).toBeDisabled());
    await act(async () => release(reply(201, submission)));
    await waitFor(() => expect(push).toHaveBeenCalled());
    expect(server.calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("repeats the same operation after a lost response instead of creating a new attempt", async () => {
    let lost = true;
    server = mockHttp(() => {
      if (lost) {
        lost = false;
        // the server got the request, the answer never reached the browser
        throw new AxiosError("Network Error", AxiosError.ERR_NETWORK);
      }
      return reply(201, submission);
    });
    const user = userEvent.setup();
    renderWithClient(<SubmitForm assignment={assignment("github")} />);

    await user.type(screen.getByLabelText("Ссылка на репозиторий GitHub"), "https://github.com/d-alekseev/notes-api");
    await user.click(screen.getByRole("button", { name: "Отправить на проверку" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Отправить на проверку" }));
    await waitFor(() => expect(push).toHaveBeenCalled());

    const keys = server.calls.map((c) => c.headers.get("Idempotency-Key"));
    expect(keys).toHaveLength(2);
    expect(keys[0]).toEqual(expect.stringMatching(/^[0-9a-f-]{36}$/));
    expect(keys[1]).toBe(keys[0]);
  });

  it("blocks submission after the deadline", () => {
    server = mockHttp(() => reply(500));
    renderWithClient(<SubmitForm assignment={assignment("github", { can_submit: false })} />);
    expect(screen.getByRole("button", { name: "Отправить на проверку" })).toBeDisabled();
    expect(screen.getByText(/Срок сдачи прошёл/)).toBeInTheDocument();
  });
});

describe("SubmitForm · файл (С4а)", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  const pdf = (name = "pr2_alekseev.pdf", size = 1024) => new File([new Uint8Array(size)], name, { type: "application/pdf" });

  const handler =
    (upload: (req: MockRequest) => ReturnType<typeof reply> | Promise<ReturnType<typeof reply>>) => (req: MockRequest) => {
      if (req.url === "/files/limits") return reply(200, limits);
      if (req.url === "/files") return upload(req);
      if (req.url.endsWith("/submissions")) return reply(201, { ...submission, status: "reviewing" });
      return reply(404);
    };

  it("requires a file before submitting", async () => {
    server = mockHttp(handler(() => reply(500)));
    const user = userEvent.setup();
    renderWithClient(<SubmitForm assignment={assignment("file")} />);

    await user.click(screen.getByRole("button", { name: "Отправить на проверку" }));
    expect(await screen.findByText("Загрузите файл работы")).toBeInTheDocument();
    expect(server.calls.some((c) => c.url.endsWith("/submissions"))).toBe(false);
  });

  it("rejects an unsupported type without uploading", async () => {
    server = mockHttp(handler(() => reply(500)));
    renderWithClient(<SubmitForm assignment={assignment("file")} />);
    expect(await screen.findByText("PDF, DOCX или TXT, до 20 МБ")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Файл работы"), {
      target: { files: [new File(["x"], "photo.png", { type: "image/png" })] },
    });

    expect(await screen.findByText(/Этот тип файла не поддерживается/)).toBeInTheDocument();
    expect(server.calls.some((c) => c.url === "/files")).toBe(false);
  });

  it("shows the server upload error (413)", async () => {
    server = mockHttp(handler(() => problem(413, "file.too_large")));
    const user = userEvent.setup();
    renderWithClient(<SubmitForm assignment={assignment("file")} />);
    await screen.findByText("PDF, DOCX или TXT, до 20 МБ");

    await user.upload(screen.getByLabelText("Файл работы"), pdf());
    expect(await screen.findByText("Файл слишком большой")).toBeInTheDocument();
  });

  it("uploads with progress, allows removing and submits the file id", async () => {
    let release: (value: ReturnType<typeof reply>) => void = () => undefined;
    server = mockHttp(
      handler((req) => {
        expect(req.data).toBeInstanceOf(FormData);
        expect((req.data as FormData).get("kind")).toBe("submission");
        return new Promise((resolve) => (release = resolve));
      }),
    );
    const user = userEvent.setup();
    renderWithClient(<SubmitForm assignment={assignment("file")} />);
    await screen.findByText("PDF, DOCX или TXT, до 20 МБ");

    await user.upload(screen.getByLabelText("Файл работы"), pdf());
    expect(await screen.findByText(/Загрузка… 0 %/)).toBeInTheDocument();
    // пока файл грузится, отправить работу без file_id нельзя
    expect(screen.getByRole("button", { name: "Отправить на проверку" })).toBeDisabled();
    await act(async () =>
      release(
        reply(201, {
          id: "f1",
          kind: "submission",
          original_name: "pr2_alekseev.pdf",
          content_type: "application/pdf",
          size_bytes: 1024,
          page_count: 11,
        }),
      ),
    );
    expect(await screen.findByText("11 страниц · загружен")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Отправить на проверку" })).toBeEnabled();

    // удалить и загрузить заново
    await user.click(screen.getByRole("button", { name: "Удалить pr2_alekseev.pdf" }));
    expect(screen.queryByText("11 страниц · загружен")).not.toBeInTheDocument();
    await user.upload(screen.getByLabelText("Файл работы"), pdf());
    await act(async () =>
      release(
        reply(201, {
          id: "f2",
          kind: "submission",
          original_name: "pr2_alekseev.pdf",
          content_type: "application/pdf",
          size_bytes: 1024,
          page_count: null,
        }),
      ),
    );
    expect(await screen.findByText("1 КБ · загружен")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Отправить на проверку" }));
    await waitFor(() => expect(push).toHaveBeenCalled());
    const sent = server.calls.find((c) => c.url.endsWith("/submissions"));
    expect(sent?.data).toEqual({ file_id: "f2", comment: null });
  });
});
