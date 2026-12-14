import { http, refreshAccessToken, useSessionStore, ApiError } from "@/shared/api";
import { mockHttp, problem, reply } from "@/shared/lib/test/mock-http";

const resetSession = () => useSessionStore.setState({ accessToken: null, status: "unknown" });

describe("http client: auth refresh interceptor", () => {
  let server: ReturnType<typeof mockHttp> | null = null;

  beforeEach(resetSession);
  afterEach(() => server?.restore());

  it("adds the bearer token from memory", async () => {
    useSessionStore.getState().setAccessToken("t1");
    server = mockHttp(() => reply(200, { ok: true }));

    await http.get("/me");

    expect(server.calls[0].headers.get("Authorization")).toBe("Bearer t1");
  });

  it("refreshes once on 401 and retries the request with the new token", async () => {
    useSessionStore.getState().setAccessToken("expired");
    server = mockHttp((req) => {
      if (req.url === "/auth/refresh") return reply(200, { access_token: "fresh", token_type: "bearer", expires_in: 900 });
      return req.headers.get("Authorization") === "Bearer fresh" ? reply(200, { id: 1 }) : problem(401, "auth.unauthorized");
    });

    const response = await http.get("/me");

    expect(response.data).toEqual({ id: 1 });
    expect(server.calls.map((c) => c.url)).toEqual(["/me", "/auth/refresh", "/me"]);
    expect(useSessionStore.getState()).toMatchObject({ accessToken: "fresh", status: "authenticated" });
  });

  it("shares a single refresh between parallel 401 responses", async () => {
    useSessionStore.getState().setAccessToken("expired");
    let refreshes = 0;
    server = mockHttp(async (req) => {
      if (req.url === "/auth/refresh") {
        refreshes += 1;
        await new Promise((resolve) => setTimeout(resolve, 10));
        return reply(200, { access_token: "fresh" });
      }
      return req.headers.get("Authorization") === "Bearer fresh" ? reply(200, req.url) : problem(401, "auth.unauthorized");
    });

    const results = await Promise.all([http.get("/a"), http.get("/b"), http.get("/c")]);

    expect(results.map((r) => r.data)).toEqual(["/a", "/b", "/c"]);
    expect(refreshes).toBe(1);
  });

  it("clears the session when refresh is rejected and fails the original request", async () => {
    useSessionStore.getState().setAccessToken("expired");
    server = mockHttp(() => problem(401, "auth.unauthorized"));

    await expect(http.get("/me")).rejects.toMatchObject({ name: "ApiError", status: 401 });
    expect(useSessionStore.getState()).toMatchObject({ accessToken: null, status: "anonymous" });
    expect(server.calls.map((c) => c.url)).toEqual(["/me", "/auth/refresh"]);
  });

  it("does not refresh for requests marked skipAuthRefresh (login)", async () => {
    server = mockHttp(() => problem(401, "auth.unauthorized", { detail: "Invalid credentials" }));

    await expect(http.post("/auth/login", {}, { skipAuthRefresh: true })).rejects.toBeInstanceOf(ApiError);
    expect(server.calls).toHaveLength(1);
  });

  it("keeps the session on network/5xx refresh errors", async () => {
    useSessionStore.getState().setAccessToken("t");
    server = mockHttp(() => problem(503, "external.unavailable"));

    await expect(refreshAccessToken()).rejects.toMatchObject({ status: 503 });
    expect(useSessionStore.getState().status).toBe("authenticated");
  });

  it("parses Problem Details into ApiError with field errors", async () => {
    server = mockHttp(() =>
      problem(422, "validation.failed", {
        detail: "Validation failed",
        errors: [
          { field: "body.deadline_date", message: "Дата в прошлом", code: "past" },
          { field: "title", message: "Обязательное поле", code: "required" },
        ],
      }),
    );

    const error = await http.post("/x", {}).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 422,
      code: "validation.failed",
      fieldErrors: { deadline_date: ["Дата в прошлом"], title: ["Обязательное поле"] },
    });
  });
});

describe("http client: session bootstrap", () => {
  let server: ReturnType<typeof mockHttp> | null = null;
  afterEach(() => server?.restore());

  it("waits for the shared refresh before the first request while the session is unknown", async () => {
    useSessionStore.setState({ accessToken: null, status: "unknown" });
    server = mockHttp((req) =>
      req.url === "/auth/refresh"
        ? reply(200, { access_token: "boot", expires_in: 900 })
        : reply(200, req.headers.get("Authorization")),
    );

    const [a, b] = await Promise.all([http.get("/a"), http.get("/b")]);

    expect([a.data, b.data]).toEqual(["Bearer boot", "Bearer boot"]);
    expect(server.calls.map((c) => c.url)).toEqual(["/auth/refresh", "/a", "/b"]);
  });
});
