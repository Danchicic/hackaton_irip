"""Deterministic decision logic of the fake model, keyed by the task in the context block."""

from itertools import count
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage

from skillproof_agents.infrastructure.llm.fake import assignment, assistant, profile, review
from skillproof_agents.infrastructure.llm.fake.common import (
    context_index,
    extract_context,
    observations,
)

_ids = count(1)


def _call_id() -> str:
    return f"fake_call_{next(_ids)}"


def _tool_call(name: str, args: dict[str, Any]) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": _call_id(), "type": "tool_call"}])


class FakeBrain:
    def respond(self, messages: list[BaseMessage], tool_names: list[str], tool_choice: Any) -> AIMessage:
        ctx = _scenario_as_requirement(extract_context(messages))
        task = ctx.get("task", "")
        start = context_index(messages)
        turn = observations(messages[start + 1 :] if start >= 0 else messages)
        if self._is_structured(tool_names, tool_choice):
            return _tool_call(tool_names[0], self._structured(tool_names[0], ctx, turn))
        action: tuple[str, dict[str, Any]] | None = None
        if task.startswith("assignment"):
            action = assignment.next_action(ctx, turn, tool_names) if tool_names else None
            if action is None:
                return AIMessage(content="Источники изучены, формирую черновик.")
        elif task == "check_requirement":
            action = review.next_action(ctx, turn, tool_names) if tool_names else None
            if action is None:
                return AIMessage(content="Данных достаточно для вывода по требованию.")
        elif task == "teacher_summary":
            return AIMessage(content=review.teacher_summary(ctx))
        elif task == "assistant_message":
            history = observations(messages)
            action = assistant.next_action(ctx, turn, history, tool_names) if tool_names else None
            if action is None:
                return AIMessage(content=assistant.final_text(ctx, turn))
        else:
            return AIMessage(content="Готово.")
        return _tool_call(*action)

    @staticmethod
    def _is_structured(tool_names: list[str], tool_choice: Any) -> bool:
        return len(tool_names) == 1 and tool_choice not in (None, "auto", "none") and tool_names[0][:1].isupper()

    @staticmethod
    def _structured(schema: str, ctx: dict[str, Any], turn: list[Any]) -> dict[str, Any]:
        match schema:
            case "AssignmentProposal":
                return assignment.proposal(ctx, turn)
            case "VerdictOut" if ctx.get("task") == "cross_check_requirement":
                # The fake model already finds leaks inside the requirement branch: keep the verdict.
                return {**ctx["current_verdict"], "evidence_ids": [], "assumptions": []}
            case "VerdictOut":
                return review.verdict(ctx, turn)
            case "IndividualQuestionsOut":
                return review.individual_questions(ctx)
            case "StudentFeedbackOut":
                return review.student_feedback(ctx)
            case "ObservationsOut":
                return profile.observations(ctx)
            case "PreferenceSelectionOut":
                return assignment.select_preferences(ctx)
        raise ValueError(f"fake model has no structured output for {schema}")


def _scenario_as_requirement(ctx: dict[str, Any]) -> dict[str, Any]:
    """The fake model runs an approved scenario like a requirement made of its steps and expectation."""
    if ctx.get("task") != "run_scenario":
        return ctx
    scenario = ctx.get("scenario") or {}
    text = " ".join(
        [str(scenario.get("title") or ""), *map(str, scenario.get("steps") or []), str(scenario.get("expected") or "")]
    )
    return {
        **ctx,
        "task": "check_requirement",
        "submission_format": "github",
        "requirement": {"id": scenario.get("id"), "text": text},
    }
