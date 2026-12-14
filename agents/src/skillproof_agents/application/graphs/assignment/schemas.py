"""Structured output of AssignmentAgent."""

from typing import Literal

from pydantic import BaseModel, Field


class SourceOut(BaseModel):
    """Откуда взято требование."""

    kind: Literal["methodology", "memory", "chat", "manual"] = Field(
        description="methodology — раздел методички; memory — правило памяти; chat — сообщение преподавателя"
    )
    ref: str | None = Field(
        default=None,
        description="methodology: id раздела из doc_outline/doc_read; memory: rule_id; chat: message_ref запроса",
    )
    label: str | None = Field(default=None, description="Краткая подпись, например «Методичка, раздел 3»")


class RequirementOp(BaseModel):
    op: Literal["add", "update", "remove"]
    requirement_id: str | None = Field(default=None, description="Required for update and remove")
    text: str | None = None
    check_hint: str | None = None
    sources: list[SourceOut] = Field(
        default_factory=list,
        description="Обязательно для op=add: минимум один источник. Требование без источника отклоняется.",
    )
    reason: str | None = None


class QuestionOut(BaseModel):
    kind: Literal["open", "closed"]
    text: str
    options: list[str] = Field(default_factory=list)
    correct_option: str | None = None
    reference_answer: str
    requirement_ids: list[str] = Field(default_factory=list)


class ConflictOut(BaseModel):
    requirement_ids: list[str] = Field(default_factory=list)
    description: str
    question: str


class AssignmentProposal(BaseModel):
    """Ответ AssignmentAgent: сообщение преподавателю, операции над черновиком, вопросы, противоречия."""

    message: str
    requirement_ops: list[RequirementOp] = Field(default_factory=list)
    questions: list[QuestionOut] = Field(default_factory=list)
    conflicts: list[ConflictOut] = Field(default_factory=list)
