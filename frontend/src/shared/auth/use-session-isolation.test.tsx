import { act, renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { useSessionStore } from "@/shared/api";

import { useSessionIsolation } from "./use-session-isolation";

const jwt = (sub: string) => `h.${btoa(JSON.stringify({ sub })).replace(/=+$/, "")}.s`;

function setup() {
  const queryClient = new QueryClient();
  queryClient.setQueryData(["teacher", "submissions", "s1"], { student: "Студент А", reference_answer: "секрет" });
  const wrapper = ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  renderHook(() => useSessionIsolation(), { wrapper });
  return queryClient;
}

describe("useSessionIsolation", () => {
  beforeEach(() => useSessionStore.setState({ accessToken: jwt("teacher"), subject: "teacher", status: "authenticated" }));
  afterEach(() => useSessionStore.setState({ accessToken: null, subject: null, status: "anonymous" }));

  it("keeps the cache while the same user refreshes the token", () => {
    const queryClient = setup();
    act(() => useSessionStore.getState().setAccessToken(jwt("teacher")));
    expect(queryClient.getQueryData(["teacher", "submissions", "s1"])).toBeDefined();
  });

  it("drops the previous user's data when another user's session takes over", () => {
    const queryClient = setup();
    act(() => useSessionStore.getState().setAccessToken(jwt("student")));
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
  });

  it("drops the data when the session ends", () => {
    const queryClient = setup();
    act(() => useSessionStore.getState().clearSession());
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
  });

  it("hides a page going to the back-forward cache and does not restore it with old data", () => {
    const queryClient = setup();
    const hide = new Event("pagehide") as PageTransitionEvent;
    Object.defineProperty(hide, "persisted", { value: true });
    act(() => void window.dispatchEvent(hide));
    expect(document.documentElement.style.visibility).toBe("hidden");

    const show = new Event("pageshow") as PageTransitionEvent;
    Object.defineProperty(show, "persisted", { value: true });
    const errors = jest.spyOn(console, "error").mockImplementation(() => undefined); // jsdom: reload is not implemented
    act(() => void window.dispatchEvent(show));
    errors.mockRestore();
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    document.documentElement.style.visibility = "";
  });
});

describe("useSessionIsolation · other tabs", () => {
  type Listener = ((event: MessageEvent) => void) | null;
  const bus = new Set<FakeChannel>();
  class FakeChannel {
    onmessage: Listener = null;
    constructor(readonly name: string) {
      bus.add(this);
    }
    postMessage(data: unknown) {
      for (const other of bus) if (other !== this && other.name === this.name) other.onmessage?.({ data } as MessageEvent);
    }
    close() {
      bus.delete(this);
    }
  }
  const original = (globalThis as { BroadcastChannel?: unknown }).BroadcastChannel;
  beforeAll(() => Object.defineProperty(globalThis, "BroadcastChannel", { value: FakeChannel, configurable: true }));
  afterAll(() => Object.defineProperty(globalThis, "BroadcastChannel", { value: original, configurable: true }));
  beforeEach(() => useSessionStore.setState({ accessToken: jwt("teacher"), subject: "teacher", status: "authenticated" }));

  it("tells other tabs about a new user and drops data when another tab switched the user", () => {
    const queryClient = setup();
    const otherTab = new FakeChannel("skillproof-session");
    const seen: unknown[] = [];
    otherTab.onmessage = (event) => seen.push(event.data);

    // this tab logs out: other tabs learn that the teacher session is over
    act(() => useSessionStore.getState().clearSession());
    expect(seen).toEqual([{ subject: null }]);

    // another tab logged in as a student while this one still shows a teacher screen
    act(() => useSessionStore.setState({ accessToken: jwt("teacher"), subject: "teacher", status: "authenticated" }));
    queryClient.setQueryData(["teacher", "submissions", "s1"], { reference_answer: "секрет" });
    const errors = jest.spyOn(console, "error").mockImplementation(() => undefined); // jsdom: reload is not implemented
    act(() => otherTab.postMessage({ subject: "student" }));
    errors.mockRestore();
    expect(queryClient.getQueryCache().getAll()).toHaveLength(0);
    otherTab.close();
  });
});
