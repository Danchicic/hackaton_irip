import { subscribeToAccessToken, useSessionStore } from "@/shared/api";

describe("session store", () => {
  beforeEach(() => useSessionStore.setState({ accessToken: null, status: "unknown" }));

  it("starts unknown, becomes authenticated with a token and anonymous after clear", () => {
    expect(useSessionStore.getState().status).toBe("unknown");

    useSessionStore.getState().setAccessToken("abc");
    expect(useSessionStore.getState()).toMatchObject({ accessToken: "abc", status: "authenticated" });

    useSessionStore.getState().clearSession();
    expect(useSessionStore.getState()).toMatchObject({ accessToken: null, status: "anonymous" });
  });

  it("notifies token subscribers only when the token changes", () => {
    const listener = jest.fn();
    const unsubscribe = subscribeToAccessToken(listener);

    useSessionStore.getState().setAccessToken("a");
    useSessionStore.getState().setAccessToken("a");
    useSessionStore.getState().setAccessToken("b");
    useSessionStore.getState().clearSession();
    unsubscribe();
    useSessionStore.getState().setAccessToken("c");

    expect(listener.mock.calls).toEqual([["a"], ["b"], [null]]);
  });

  it("never persists the token to web storage", () => {
    useSessionStore.getState().setAccessToken("secret");
    expect(JSON.stringify({ ...localStorage })).not.toContain("secret");
    expect(JSON.stringify({ ...sessionStorage })).not.toContain("secret");
    expect(document.cookie).not.toContain("secret");
  });
});
