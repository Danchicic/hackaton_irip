"""Structured output of AssignmentAgent."""

from typing import Literal

from pydantic import BaseModel, Field


class SourceOut(BaseModel):
    """Откуда взято требование."""

    kind: Literal["methodology", "memory", "chat", "manual", "profile"] = Field(
        description=(
            "methodology — раздел методички; memory — правило дисциплины; chat — сообщение преподавателя; "
            "profile — предпочтение из teacher_preferences"
        )
    )
    ref: str | None = Field(
        default=None,
        description=(
            "methodology: id раздела из doc_outline/doc_read; memory: rule_id; chat: message_ref запроса; "
            "profile: ref предпочтения из teacher_preferences"
        ),
    )
    label: str | None = Field(
        default=None,
        description="Краткая подпись. Для profile — как предпочтение применено здесь, одной фразой",
    )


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


class SkippedRuleOut(BaseModel):
    rule_id: str
    reason: str = Field(description="Почему правило дисциплины не относится к этому заданию")


class AssignmentProposal(BaseModel):
    """Ответ AssignmentAgent: сообщение преподавателю, операции над черновиком, вопросы, противоречия."""

    message: str
    requirement_ops: list[RequirementOp] = Field(default_factory=list)
    questions: list[QuestionOut] = Field(default_factory=list)
    conflicts: list[ConflictOut] = Field(default_factory=list)
    skipped_rules: list[SkippedRuleOut] = Field(
        default_factory=list,
        description="Правила дисциплины из memory_rules_to_cover, которые к этому заданию не применимы, с причиной",
    )
