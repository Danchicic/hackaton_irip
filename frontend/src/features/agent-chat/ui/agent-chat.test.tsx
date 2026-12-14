import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { renderWithClient } from "@/shared/lib/test/render";
import type { WsChannel, WsEvent } from "@/shared/ws";

import type { AgentChatAdapter, ChatHistory } from "../model/types";
import { AgentChat } from "./agent-chat";

type Listener = (event: WsEvent) => void;
const listeners = new Map<string, Listener>();

jest.mock("@/shared/ws/ws-instance", () => ({
  wsClient: {
    subscribe: (channel: string, onEvent: Listener) => {
      listeners.set(channel, onEvent);
      return () => listeners.delete(channel);
    },
  },
}));

function emit(channel: WsChannel, event: WsEvent["event"], data: Record<string, unknown>) {
  act(() => listeners.get(channel)?.({ type: "event", channel, event, data, ts: new Date().toISOString() }));
}

function makeAdapter(initial: ChatHistory) {
  let history = initial;
  const sent: { text: string; clientMessageId: string }[] = [];
  const adapter: AgentChatAdapter = {
    queryKey: ["test", "chat"],
    fetchHistory: jest.fn(async () => history),
    send: jest.fn(async (message) => {
      sent.push(message);
      return { chat_id: initial.chat_id, client_message_id: message.clientMessageId };
    }),
  };
  return { adapter, sent, setHistory: (next: ChatHistory) => (history = next) };
}

beforeEach(() => listeners.clear());

describe("AgentChat", () => {
  it("renders history with evidence separated from the text", async () => {
    const { adapter } = makeAdapter({
      chat_id: "c1",
      items: [
        { id: "t1", role: "teacher", text: "Запусти тесты", created_at: "2026-12-09T18:14:00Z", run_id: "r1", steps: [], evidence: [] },
        {
          id: "a1",
          role: "assistant",
          text: "Все 14 тестов прошли.",
          created_at: "2026-12-09T18:15:00Z",
          run_id: "r1",
          run_status: "completed",
          steps: [{ node: "act", tool: "run_tests", status: "finished", summary: "Запустил pytest" }],
          evidence: [{ id: "e1", kind: "test", ref: "pytest -q", excerpt: "14 passed in 1.2s" }],
        },
      ],
    });
    renderWithClient(<AgentChat adapter={adapter} sandboxStatus="deployed" />);

    expect(await screen.findByText("Все 14 тестов прошли.")).toBeInTheDocument();
    expect(screen.getByText("Запусти тесты")).toBeInTheDocument();
    expect(screen.getByText("Факты от инструментов")).toBeInTheDocument();
    expect(screen.getByText("14 passed in 1.2s")).toBeInTheDocument();
    expect(screen.getByText("Виртуальная машина запущена · репозиторий развёрнут")).toBeInTheDocument();
    expect(screen.getByText(/Ход работы/)).toBeInTheDocument();
  });

  it("subscribes before sending, streams the answer and rereads history on run.finished", async () => {
    const user = userEvent.setup();
    const { adapter, sent, setHistory } = makeAdapter({ chat_id: "c1", items: [] });
    const onRunFinished = jest.fn();
    renderWithClient(
      <AgentChat adapter={adapter} sandboxStatus="stopped" placeholder="Попросите агента проверить код…" onRunFinished={onRunFinished} />,
    );

    const input = await screen.findByLabelText("Сообщение агенту");
    await waitFor(() => expect(listeners.has("chat:c1")).toBe(true));

    await user.type(input, "Запусти тесты{Enter}");
    expect(input).toHaveValue("");
    await waitFor(() => expect(sent).toHaveLength(1));
    const cmid = sent[0].clientMessageId;
    expect(screen.getByText("Запусти тесты")).toBeInTheDocument();
    expect(screen.getByText("Агент отвечает…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Отправить" })).toBeDisabled();

    const base = { client_message_id: cmid, run_id: "r1" };
    emit("chat:c1", "sandbox.status", { ...base, status: "provisioning" });
    expect(screen.getByText("Запускаем виртуальную машину…")).toBeInTheDocument();
    emit("chat:c1", "run.started", base);
    emit("chat:c1", "run.step", { ...base, node: "act", tool: "run_tests", status: "started", summary: "Запускаю pytest" });
    expect(screen.getAllByText("Запускаю pytest").length).toBeGreaterThan(0);
    emit("chat:c1", "message.delta", { ...base, text: "Запустил pytest: " });
    emit("chat:c1", "message.delta", { ...base, text: "14 тестов" });
    expect(screen.getByText("Запустил pytest: 14 тестов")).toBeInTheDocument();

    setHistory({
      chat_id: "c1",
      items: [
        { id: "t1", role: "teacher", text: "Запусти тесты", created_at: new Date().toISOString(), run_id: "r1", steps: [], evidence: [] },
        { id: "a1", role: "assistant", text: "Запустил pytest: 14 тестов, все прошли.", created_at: new Date().toISOString(), run_id: "r1", run_status: "completed", steps: [], evidence: [] },
      ],
    });
    emit("chat:c1", "run.finished", { ...base, status: "completed", partial_reason: null });

    expect(await screen.findByText("Запустил pytest: 14 тестов, все прошли.")).toBeInTheDocument();
    await waitFor(() => expect(onRunFinished).toHaveBeenCalled());
    expect(screen.getAllByText("Запусти тесты")).toHaveLength(1);
    expect(screen.queryByText("Агент отвечает…")).not.toBeInTheDocument();
  });

  it("shows a send error and retries with the same client_message_id", async () => {
    const user = userEvent.setup();
    const { adapter } = makeAdapter({ chat_id: "c1", items: [] });
    const send = adapter.send as jest.Mock;
    send.mockRejectedValueOnce(new Error("network"));
    renderWithClient(<AgentChat adapter={adapter} />);

    await user.type(await screen.findByLabelText("Сообщение агенту"), "Привет{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("Не отправлено");
    await user.click(screen.getByRole("button", { name: "Повторить" }));
    await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
    expect(send.mock.calls[1][0].clientMessageId).toBe(send.mock.calls[0][0].clientMessageId);
  });

  it("sends a suggestion and passes draft.updated to the page", async () => {
    const user = userEvent.setup();
    const { adapter, sent } = makeAdapter({ chat_id: "c2", items: [] });
    const onDraftUpdated = jest.fn();
    renderWithClient(
      <AgentChat
        adapter={adapter}
        variant="comfortable"
        title="Чат с ИИ"
        suggestions={["Сформируй требования по методичке"]}
        onDraftUpdated={onDraftUpdated}
        composerFooter={<button type="button">Контекст</button>}
      />,
    );
    await waitFor(() => expect(listeners.has("chat:c2")).toBe(true));
    expect(screen.getByRole("button", { name: "Контекст" })).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Сформируй требования по методичке" }));
    await waitFor(() => expect(sent[0]?.text).toBe("Сформируй требования по методичке"));

    emit("chat:c2", "draft.updated", { requirement_ids: ["q1"], question_ids: [], conflicts: [], run_id: "r1", client_message_id: sent[0].clientMessageId });
    expect(onDraftUpdated).toHaveBeenCalledWith({ requirement_ids: ["q1"], question_ids: [], conflicts: [] });
  });
});
