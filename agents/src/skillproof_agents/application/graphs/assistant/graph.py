"""AssistantAgent graph: ReAct loop over the submission tools (prepare -> agent <-> tools -> finalize)."""

from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph

from skillproof_agents.application.dto import DocumentRef, is_code_format
from skillproof_agents.application.graphs.common.deps import GraphDeps
from skillproof_agents.application.graphs.common.llm import context_message, stream_ai_message
from skillproof_agents.application.interfaces.documents import DocumentError
from skillproof_agents.application.interfaces.sandbox import SandboxClient
from skillproof_agents.application.tools.base import EvidenceIdsFn, ToolContext
from skillproof_agents.application.tools.executor import ToolExecutor
from skillproof_agents.application.tools.registry import submission_toolset

HISTORY_TURNS = 6
LIMIT_REASON = "Исчерпан лимит вызовов инструментов, ответ дан по собранным данным"


class AssistantState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    request: dict[str, Any]
    draft: dict[str, Any] | None
    reply: str
    exhausted: bool
    notes: list[str]


@dataclass(slots=True)
class AssistantDeps(GraphDeps):
    sandbox: SandboxClient | None = None
    report: dict[str, Any] | None = None
    known_evidence_ids: EvidenceIdsFn | None = None
    evidence_ids_seen: list[str] = field(default_factory=list)


def trim_history(messages: list[AnyMessage], turns: int) -> list[AnyMessage]:
    """Keep the last N teacher turns; cutting at a human message keeps tool-call pairs intact."""
    human_positions = [i for i, m in enumerate(messages) if isinstance(m, HumanMessage)]
    if len(human_positions) <= turns:
        return messages
    return messages[human_positions[-turns] :]


def build_assistant_graph(
    deps: AssistantDeps, checkpointer: BaseCheckpointSaver[Any] | None
) -> CompiledStateGraph[Any, Any, Any, Any]:
    emitter = deps.emitter
    holder: dict[str, ToolExecutor] = {}

    async def executor(state: AssistantState) -> ToolExecutor:
        if "executor" in holder:
            return holder["executor"]
        request = state["request"]
        fmt = request["submission_format"]
        document = None
        ref_raw = request.get("document")
        ref = DocumentRef.model_validate(ref_raw) if ref_raw else None
        if fmt == "file" and ref is not None:
            document = await deps.document(ref)
        ctx = ToolContext(
            run_id=deps.run_id,
            settings=deps.tool_settings,
            sandbox=deps.sandbox if is_code_format(fmt) else None,
            document=document,
            document_name=ref.original_name if ref else None,
            report=deps.report,
            known_evidence_ids=deps.known_evidence_ids,
        )
        holder["executor"] = ToolExecutor(
            ctx=ctx,
            journal=deps.journal,
            tools=submission_toolset(fmt, agent="assistant"),
            emitter=emitter,
            budget=deps.budget,
            node="tools",
        )
        return holder["executor"]

    async def prepare(state: AssistantState) -> AssistantState:
        request = state["request"]
        notes: list[str] = []
        tools: list[str] = []
        try:
            tools = (await executor(state)).tool_names
        except DocumentError as exc:
            notes.append(f"Документ недоступен: {exc}")
        payload = {
            "task": "assistant_message",
            "teacher_message": request["text"],
            "submission_format": request["submission_format"],
            "requirements": request.get("requirements") or [],
            "report_available": bool(deps.report),
            # `stopped`: the selected attempt's environment is not running; `app_deploy` launches it.
            "sandbox_status": request.get("sandbox_status"),
            "available_tools": tools,
            "run_id": str(deps.run_id),
            "notes": notes,
        }
        emitter.step("prepare", "finished", "Контекст сдачи подготовлен")
        return {
            "messages": [context_message(payload, request["text"])],
            "draft": None,
            "reply": "",
            "exhausted": False,
            "notes": notes,
        }

    async def agent(state: AssistantState) -> AssistantState:
        exhausted = state.get("exhausted", False) or deps.usage.exhausted
        tools: list[dict[str, Any]] | None = None
        if not exhausted and not state.get("notes"):
            tools = (await executor(state)).openai_tools()
        messages: list[BaseMessage] = [
            SystemMessage(content=deps.prompt.text),
            *trim_history(list(state.get("messages", [])), HISTORY_TURNS),
        ]
        if exhausted:
            messages.append(HumanMessage(content="Лимит инструментов исчерпан. Ответь по уже собранным данным."))
        ai = await stream_ai_message(deps.model, messages, tools=tools, emitter=emitter, usage=deps.usage)
        return {"messages": [ai], "exhausted": exhausted}

    def route(state: AssistantState) -> Literal["tools", "finalize"]:
        last = state["messages"][-1]
        if isinstance(last, AIMessage) and last.tool_calls and not state.get("exhausted"):
            return "tools"
        return "finalize"

    async def tools_node(state: AssistantState) -> AssistantState:
        last = state["messages"][-1]
        assert isinstance(last, AIMessage)
        tool_executor = await executor(state)
        results: list[AnyMessage] = []
        draft = state.get("draft")
        exhausted = False
        for call in last.tool_calls:
            execution = await tool_executor.execute(
                name=call["name"], args=call["args"], call_id=call["id"] or "", scope="chat"
            )
            deps.evidence_ids_seen.extend(str(e.id) for e in execution.evidence)
            if execution.draft is not None:
                draft = execution.draft
                emitter.draft(draft)
            exhausted = exhausted or execution.limit_reached
            results.append(
                ToolMessage(content=execution.to_message_content(), tool_call_id=call["id"] or "", name=call["name"])
            )
        return {"messages": results, "draft": draft, "exhausted": exhausted or deps.budget.exhausted}

    async def finalize(state: AssistantState) -> AssistantState:
        last = state["messages"][-1]
        reply = last.text if isinstance(last, AIMessage) else ""
        emitter.step("finalize", "finished", "Ответ готов")
        return {"reply": reply}

    graph = StateGraph(AssistantState)
    graph.add_node("prepare", prepare)
    graph.add_node("agent", agent)
    graph.add_node("tools", tools_node)
    graph.add_node("finalize", finalize)
    graph.add_edge(START, "prepare")
    graph.add_edge("prepare", "agent")
    graph.add_conditional_edges("agent", route, ["tools", "finalize"])
    graph.add_edge("tools", "agent")
    graph.add_edge("finalize", END)
    return graph.compile(checkpointer=checkpointer)
