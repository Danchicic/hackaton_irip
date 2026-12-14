"""Structured outputs of ReviewAgent."""

from typing import Literal

from pydantic import BaseModel, Field


class VerdictOut(BaseModel):
    """Результат проверки одного требования."""

    status: Literal["passed", "failed", "not_checked"]
    explanation: str
    evidence_ids: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class IndividualQuestionOut(BaseModel):
    text: str
    basis: str
    reference_answer: str
    requirement_id: str | None = None


class IndividualQuestionsOut(BaseModel):
    """Индивидуальные вопросы к защите по этой работе."""

    questions: list[IndividualQuestionOut]


class FeedbackItemOut(BaseModel):
    requirement_id: str
    text: str


class StudentFeedbackOut(BaseModel):
    """Замечания студенту без готового исправления."""

    items: list[FeedbackItemOut]
