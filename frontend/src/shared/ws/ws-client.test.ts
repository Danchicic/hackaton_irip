import { WsClient } from "./ws-client";
import type { WsEvent } from "./protocol";

class FakeSocket {
  static instances: FakeSocket[] = [];
  readyState = 0;
  sent: unknown[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(public url: string) {
    FakeSocket.instances.push(this);
  }
  send(data: string) {
    this.sent.push(JSON.parse(data));
  }
  close() {
    this.readyState = 3;
  }
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  receive(message: unknown) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
  drop() {
    this.readyState = 3;
    this.onclose?.();
  }
}

function setup(token: string | null = "t1") {
  let current = token;
  const tokenListeners = new Set<(t: string | null) => void>();
  const onAuthError = jest.fn();
  const client = new WsClient({
    url: () => "ws://test/api/ws",
    getToken: () => current,
    onTokenChange: (l) => {
      tokenListeners.add(l);
      return () => tokenListeners.delete(l);
    },
    onAuthError,
    WebSocketImpl: FakeSocket as unknown as typeof WebSocket,
    pingIntervalMs: 1_000_000,
  });
  const setToken = (t: string | null) => {
    current = t;
    tokenListeners.forEach((l) => l(t));
  };
  return { client, setToken, onAuthError, socket: () => FakeSocket.instances.at(-1)! };
}

const event = (channel: string, name = "submission.status_changed"): WsEvent =>
  ({ type: "event", channel, event: name, data: {}, ts: "2026-12-14T00:00:00Z" }) as WsEvent;

describe("WsClient", () => {
  beforeEach(() => {
    FakeSocket.instances = [];
    jest.useFakeTimers();
  });
  afterEach(() => jest.useRealTimers());

  it("connects lazily, sends auth first and then subscribe", () => {
    const { client, socket } = setup();
    expect(FakeSocket.instances).toHaveLength(0);

    client.subscribe("submission:1", jest.fn());
    socket().open();

    expect(socket().sent).toEqual([
      { type: "auth", token: "t1" },
      { type: "subscribe", channel: "submission:1" },
    ]);
  });

  it("does not connect without a token", () => {
    const { client } = setup(null);
    client.subscribe("submission:1", jest.fn());
    expect(FakeSocket.instances).toHaveLength(0);
  });

  it("dispatches events to channel listeners and shares one server subscription", () => {
    const { client, socket } = setup();
    const a = jest.fn();
    const b = jest.fn();
    const other = jest.fn();
    const offA = client.subscribe("submission:1", a);
    client.subscribe("submission:1", b);
    client.subscribe("chat:9", other);
    socket().open();

    socket().receive(event("submission:1"));
    offA();
    socket().receive(event("submission:1"));

    expect(a).toHaveBeenCalledTimes(1);
    expect(b).toHaveBeenCalledTimes(2);
    expect(other).not.toHaveBeenCalled();
    const subscribes = socket().sent.filter((m) => (m as { type: string }).type === "subscribe");
    expect(subscribes).toHaveLength(2);
  });

  it("re-sends auth when the access token changes, without reconnecting", () => {
    const { client, socket, setToken } = setup();
    client.subscribe("submission:1", jest.fn());
    socket().open();

    setToken("t2");

    expect(FakeSocket.instances).toHaveLength(1);
    expect(socket().sent.at(-1)).toEqual({ type: "auth", token: "t2" });
  });

  it("reconnects after a drop, resubscribes and asks listeners to refetch", () => {
    const { client, socket } = setup();
    const onReconnect = jest.fn();
    client.subscribe("assignment:5", jest.fn(), onReconnect);
    socket().open();
    expect(onReconnect).not.toHaveBeenCalled();

    socket().drop();
    jest.advanceTimersByTime(1_000);
    expect(FakeSocket.instances).toHaveLength(2);
    socket().open();

    expect(socket().sent).toEqual([
      { type: "auth", token: "t1" },
      { type: "subscribe", channel: "assignment:5" },
    ]);
    expect(onReconnect).toHaveBeenCalledTimes(1);
  });

  it("asks for a token refresh when the server rejects auth", () => {
    const { client, socket, onAuthError } = setup();
    client.subscribe("submission:1", jest.fn());
    socket().open();

    socket().receive({ type: "error", code: "auth.unauthorized", detail: "expired" });

    expect(onAuthError).toHaveBeenCalledTimes(1);
  });

  it("closes the socket when the last subscriber leaves", () => {
    const { client, socket } = setup();
    const off = client.subscribe("submission:1", jest.fn());
    socket().open();

    off();

    expect(socket().sent.at(-1)).toEqual({ type: "unsubscribe", channel: "submission:1" });
    expect(socket().readyState).toBe(3);
    expect(client.getStatus()).toBe("idle");
  });
});
