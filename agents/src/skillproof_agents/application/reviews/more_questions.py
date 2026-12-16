""" "Сгенерировать ещё" for individual questions over a finished review report."""

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage

from skillproof_agents.application.graphs.common.llm import (
    TokenUsage,
    context_message,
    invoke_structured,
)
from skillproof_agents.application.graphs.review.schemas import IndividualQuestionsOut
from skillproof_agents.application.interfaces.llm import StructuredMethod
from skillproof_agents.application.prompts import Prompt
from skillproof_agents.application.reviews.question_binding import QUESTIONS_INSTRUCTION, bind_to_code


async def generate_more_questions(
    *,
    model: BaseChatModel,
    method: StructuredMethod,
    prompt: Prompt,
    source_request: dict[str, Any],
    teacher_result: dict[str, Any],
    count: int,
    instructions: str | None,
    usage: TokenUsage,
) -> list[dict[str, Any]]:
    evidence = {e["id"]: e for e in teacher_result.get("evidence", [])}
    by_id = {r["requirement_id"]: r for r in teacher_result.get("requirements", [])}
    requirements = []
    for requirement in source_request.get("requirements", []):
        verdict = by_id.get(str(requirement["id"]), {})
        requirements.append(
            {
                "id": str(requirement["id"]),
                "text": requirement["text"],
                "status": verdict.get("status"),
                "explanation": verdict.get("explanation"),
                "evidence": [evidence[e] for e in verdict.get("evidence_ids", []) if e in evidence],
            }
        )
    existing = [q["text"] for q in teacher_result.get("individual_questions", [])]
    payload = {
        "task": "individual_questions",
        "count": count,
        "submission_format": source_request.get("submission_format"),
        "requirements": requirements,
        "existing_questions": existing,
        "teacher_instructions": instructions,
    }

    def validate(out: IndividualQuestionsOut) -> list[str]:
        errors = [] if out.questions else ["Нужен хотя бы один вопрос"]
        repeats = [q.text for q in out.questions if q.text in existing]
        if repeats:
            errors.append(f"Вопросы повторяют уже существующие: {repeats}")
        return errors

    out = await invoke_structured(
        model,
        IndividualQuestionsOut,
        [
            SystemMessage(content=prompt.text),
            context_message(payload, "\n".join(filter(None, [QUESTIONS_INSTRUCTION, instructions]))),
        ],
        method=method,
        validate=validate,
        usage=usage,
    )
    return bind_to_code([q.model_dump() for q in out.questions[:count]], requirements)
