import { subscribeToAccessToken, subscribeToUserChange, useSessionStore } from "@/shared/api";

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

describe("user change", () => {
  const jwt = (sub: string) => `h.${btoa(JSON.stringify({ sub, role: "teacher" })).replace(/=+$/, "")}.s`;
  beforeEach(() => useSessionStore.setState({ accessToken: null, subject: null, status: "unknown" }));

  it("reads the user id from the access token", () => {
    useSessionStore.getState().setAccessToken(jwt("u-1"));
    expect(useSessionStore.getState().subject).toBe("u-1");
  });

  it("fires on logout and on another user, not on login or a refresh of the same user", () => {
    const listener = jest.fn();
    const unsubscribe = subscribeToUserChange(listener);

    useSessionStore.getState().setAccessToken(jwt("teacher"));
    useSessionStore.getState().setAccessToken(jwt("teacher"));
    expect(listener).not.toHaveBeenCalled();

    // another tab logged in as a student: the next refresh brings their token
    useSessionStore.getState().setAccessToken(jwt("student"));
    expect(listener).toHaveBeenCalledTimes(1);

    useSessionStore.getState().clearSession();
    expect(listener).toHaveBeenCalledTimes(2);
    unsubscribe();
  });
});
