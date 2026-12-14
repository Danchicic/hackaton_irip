import type { WsChannel, WsClientMessage, WsEvent, WsServerError } from "./protocol";
import { parseServerMessage } from "./protocol";

export type WsStatus = "idle" | "connecting" | "open" | "closed";

type EventListener = (event: WsEvent) => void;
type ReconnectListener = () => void;

type ChannelEntry = {
  listeners: Set<EventListener>;
  reconnectListeners: Set<ReconnectListener>;
};

export type WsClientOptions = {
  /** Полный URL сокета; по умолчанию собирается из `location` и пути. */
  url: () => string;
  /** Текущий access-токен из памяти. */
  getToken: () => string | null;
  /** Подписка на смену токена; возвращает отписку. */
  onTokenChange: (listener: (token: string | null) => void) => () => void;
  /** Вызывается, когда сервер отверг `auth` (обычно — истёк токен). */
  onAuthError?: () => void;
  /** Реализация WebSocket (подменяется в тестах). */
  WebSocketImpl?: typeof WebSocket;
  pingIntervalMs?: number;
  maxBackoffMs?: number;
};

/**
 * Один WebSocket на приложение (`docs/backend/prd.md`, раздел 6):
 * - соединение открывается, когда есть токен и хотя бы одна подписка;
 * - первым сообщением `auth`, затем `subscribe` на все активные каналы;
 * - при смене токена отправляет новый `auth` без переподключения;
 * - переподключается с экспоненциальной задержкой и после этого сообщает
 *   подписчикам `onReconnect` — они перечитывают данные по REST.
 */
export class WsClient {
  private socket: WebSocket | null = null;
  private status: WsStatus = "idle";
  private channels = new Map<WsChannel, ChannelEntry>();
  private attempt = 0;
  private hadConnection = false;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private unsubscribeToken: (() => void) | null = null;

  constructor(private readonly options: WsClientOptions) {}

  getStatus(): WsStatus {
    return this.status;
  }

  /**
   * Подписка на канал. Несколько подписчиков одного канала делят одну серверную подписку.
   * Возвращает функцию отписки.
   */
  subscribe(
    channel: WsChannel,
    listener: EventListener,
    onReconnect?: ReconnectListener,
  ): () => void {
    let entry = this.channels.get(channel);
    const isNew = !entry;
    if (!entry) {
      entry = { listeners: new Set(), reconnectListeners: new Set() };
      this.channels.set(channel, entry);
    }
    entry.listeners.add(listener);
    if (onReconnect) entry.reconnectListeners.add(onReconnect);

    this.ensureTokenWatch();
    if (isNew && this.status === "open") this.send({ type: "subscribe", channel });
    this.ensureConnected();

    return () => {
      const current = this.channels.get(channel);
      if (!current) return;
      current.listeners.delete(listener);
      if (onReconnect) current.reconnectListeners.delete(onReconnect);
      if (current.listeners.size === 0) {
        this.channels.delete(channel);
        if (this.status === "open") this.send({ type: "unsubscribe", channel });
      }
      if (this.channels.size === 0) this.disconnect();
    };
  }

  /** Закрыть соединение и забыть подписки (выход из системы). */
  reset(): void {
    this.channels.clear();
    this.disconnect();
  }

  private ensureTokenWatch() {
    if (this.unsubscribeToken) return;
    this.unsubscribeToken = this.options.onTokenChange((token) => {
      if (!token) {
        this.disconnect();
        return;
      }
      if (this.status === "open") this.send({ type: "auth", token });
      else this.ensureConnected();
    });
  }

  private ensureConnected() {
    if (this.socket || this.reconnectTimer || this.channels.size === 0) return;
    if (!this.options.getToken()) return;
    this.connect();
  }

  private connect() {
    const Impl = this.options.WebSocketImpl ?? WebSocket;
    this.status = "connecting";
    const socket = new Impl(this.options.url());
    this.socket = socket;

    socket.onopen = () => {
      const token = this.options.getToken();
      if (!token) {
        socket.close();
        return;
      }
      this.status = "open";
      this.attempt = 0;
      this.send({ type: "auth", token });
      for (const channel of this.channels.keys()) this.send({ type: "subscribe", channel });
      this.startPing();
      if (this.hadConnection) this.notifyReconnect();
      this.hadConnection = true;
    };

    socket.onmessage = (message: MessageEvent) => {
      const parsed = parseServerMessage(message.data);
      if (!parsed) return;
      if (parsed.type === "event") this.dispatch(parsed);
      else if (parsed.type === "error") this.handleError(parsed);
    };

    socket.onclose = () => {
      if (this.socket !== socket) return;
      this.socket = null;
      this.status = "closed";
      this.stopPing();
      this.scheduleReconnect();
    };

    socket.onerror = () => {
      // onclose придёт следом и запустит переподключение
    };
  }

  private dispatch(event: WsEvent) {
    const entry = this.channels.get(event.channel);
    if (!entry) return;
    for (const listener of [...entry.listeners]) listener(event);
  }

  private handleError(error: WsServerError) {
    // коды ошибок backend: area.action.reason; всё про аутентификацию — `auth.*`
    if (error.code.startsWith("auth.")) this.options.onAuthError?.();
  }

  private notifyReconnect() {
    for (const entry of this.channels.values()) {
      for (const listener of [...entry.reconnectListeners]) listener();
    }
  }

  private scheduleReconnect() {
    if (this.channels.size === 0 || this.reconnectTimer) return;
    const max = this.options.maxBackoffMs ?? 30_000;
    const base = Math.min(max, 1_000 * 2 ** this.attempt);
    const delay = base / 2 + Math.random() * (base / 2);
    this.attempt += 1;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.ensureConnected();
    }, delay);
  }

  private startPing() {
    this.stopPing();
    const interval = this.options.pingIntervalMs ?? 25_000;
    this.pingTimer = setInterval(() => this.send({ type: "ping" }), interval);
  }

  private stopPing() {
    if (this.pingTimer) clearInterval(this.pingTimer);
    this.pingTimer = null;
  }

  private disconnect() {
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    this.reconnectTimer = null;
    this.stopPing();
    const socket = this.socket;
    this.socket = null;
    this.status = "idle";
    this.attempt = 0;
    this.hadConnection = false;
    if (socket) {
      socket.onclose = null;
      socket.close();
    }
  }

  private send(message: WsClientMessage) {
    if (this.socket?.readyState === 1 /* OPEN */) this.socket.send(JSON.stringify(message));
  }
}
