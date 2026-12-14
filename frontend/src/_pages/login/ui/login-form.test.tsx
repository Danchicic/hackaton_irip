import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { useSessionStore } from "@/shared/api";
import { mockHttp, problem, reply } from "@/shared/lib/test/mock-http";
import { renderWithClient } from "@/shared/lib/test/render";

import { LoginForm } from "./login-form";

const teacher = {
  id: "00000000-0000-0000-0000-000000000001",
  login: "teacher",
  full_name: "Тестова Анна Сергеевна",
  short_name: "Анна Сергеевна",
  role: "teacher",
  group: null,
  semester: null,
  timezone: "Europe/Moscow",
};

describe("LoginForm", () => {
  let server: ReturnType<typeof mockHttp> | null = null;

  beforeEach(() => useSessionStore.setState({ accessToken: null, status: "anonymous" }));
  afterEach(() => server?.restore());

  const fill = async (login: string, password: string) => {
    const user = userEvent.setup();
    if (login) await user.type(screen.getByLabelText("Логин"), login);
    if (password) await user.type(screen.getByLabelText("Пароль"), password);
    await user.click(screen.getByRole("button", { name: "Войти" }));
  };

  it("shows required-field errors and does not call the API", async () => {
    server = mockHttp(() => reply(500));
    renderWithClient(<LoginForm onSuccess={jest.fn()} />);

    await fill("", "");

    expect(await screen.findByText("Введите логин")).toBeInTheDocument();
    expect(screen.getByText("Введите пароль")).toBeInTheDocument();
    expect(screen.getByLabelText("Логин")).toHaveAttribute("aria-invalid", "true");
    expect(server.calls).toHaveLength(0);
  });

  it("logs in, keeps the token in memory and returns the profile", async () => {
    server = mockHttp((req) => {
      if (req.url === "/auth/login") return reply(200, { access_token: "tok", token_type: "bearer", expires_in: 900 });
      if (req.url === "/me") return reply(200, teacher);
      return reply(404);
    });
    const onSuccess = jest.fn();
    renderWithClient(<LoginForm onSuccess={onSuccess} />);

    await fill("teacher", "teacher123");

    await waitFor(() => expect(onSuccess).toHaveBeenCalledWith(expect.objectContaining({ role: "teacher" })));
    expect(server.calls[0]).toMatchObject({ method: "POST", url: "/auth/login", data: { login: "teacher", password: "teacher123" } });
    expect(server.calls[1].headers.get("Authorization")).toBe("Bearer tok");
    expect(useSessionStore.getState().accessToken).toBe("tok");
  });

  it("shows a clear message on wrong credentials without trying to refresh", async () => {
    server = mockHttp(() => problem(401, "auth.invalid_credentials", { detail: "Неверный логин или пароль" }));
    const onSuccess = jest.fn();
    renderWithClient(<LoginForm onSuccess={onSuccess} />);

    await fill("teacher", "wrong");

    expect(await screen.findByRole("alert")).toHaveTextContent("Неверный логин или пароль");
    expect(server.calls.map((c) => c.url)).toEqual(["/auth/login"]);
    expect(onSuccess).not.toHaveBeenCalled();
  });

  it("puts server validation errors next to the fields", async () => {
    server = mockHttp(() =>
      problem(422, "validation.failed", {
        errors: [{ field: "body.login", message: "Логин не найден в системе", code: "invalid" }],
      }),
    );
    renderWithClient(<LoginForm onSuccess={jest.fn()} />);

    await fill("ghost", "secret");

    expect(await screen.findByText("Логин не найден в системе")).toBeInTheDocument();
    expect(screen.getByLabelText("Логин")).toHaveAttribute("aria-invalid", "true");
  });

  it("disables the submit button while the request is pending", async () => {
    let release: (value: { status: number; data?: unknown }) => void = () => undefined;
    server = mockHttp(() => new Promise((resolve) => (release = resolve)));
    renderWithClient(<LoginForm onSuccess={jest.fn()} />);

    await fill("teacher", "teacher123");

    await waitFor(() => expect(screen.getByRole("button", { name: /Войти/ })).toBeDisabled());
    release({ status: 503 });
    await waitFor(() => expect(screen.getByRole("button", { name: /Войти/ })).toBeEnabled());
  });

  it("links to the password recovery page", () => {
    renderWithClient(<LoginForm onSuccess={jest.fn()} />);
    expect(screen.getByRole("link", { name: "Забыли пароль?" })).toHaveAttribute("href", "/forgot-password");
  });
});
