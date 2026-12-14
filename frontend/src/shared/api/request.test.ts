import { mockHttp, reply } from "@/shared/lib/test/mock-http";

import { apiGet, apiPost, buildUrl } from "./request";

describe("typed request helpers", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("strips the /api prefix (baseURL) and substitutes path params", () => {
    expect(buildUrl("/api/me")).toBe("/me");
    expect(buildUrl("/api/teacher/assignments/{id}/draft", { id: "a b" })).toBe("/teacher/assignments/a%20b/draft");
    expect(() => buildUrl("/api/teacher/assignments/{id}")).toThrow(/Missing path param "id"/);
  });

  it("sends body and returns response data", async () => {
    server = mockHttp((req) => reply(200, { access_token: "x", echo: req.data }));

    const data = await apiPost("/api/auth/login", { body: { login: "l", password: "p" }, skipAuthRefresh: true });

    expect(server.calls[0]).toMatchObject({ method: "POST", url: "/auth/login" });
    expect(data.access_token).toBe("x");
  });

  it("checks request shapes at compile time", () => {
    server = mockHttp(() => reply(200, {}));
    // Эти вызовы не выполняются: проверяются только типы.
    const typeOnly = () => {
      // @ts-expect-error — тело входа обязательно
      void apiPost("/api/auth/login");
      // @ts-expect-error — неизвестный путь
      void apiGet("/api/does-not-exist");
      // @ts-expect-error — лишнее поле тела
      void apiPost("/api/auth/login", { body: { login: "l", password: "p", extra: 1 } });
    };
    expect(typeof typeOnly).toBe("function");
  });
});
