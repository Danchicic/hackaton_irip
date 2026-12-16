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


class SkippedPreferenceOut(BaseModel):
    ref: str = Field(description="ref предпочтения из teacher_preferences")
    reason: str = Field(description="Почему предпочтение не применено в этом задании")


class PreferenceFeedbackOut(BaseModel):
    """Что преподаватель сказал в этом сообщении о предпочтении из профиля."""

    ref: str = Field(description="ref из teacher_preferences, applied_preferences или disputed_preferences")
    decision: Literal["only_here", "stop_future", "unclear", "resume"] = Field(
        description=(
            "only_here — не применять только в этой работе («только здесь», «в этой работе не нужно»); "
            "stop_future — больше не предлагать в новых заданиях; "
            "unclear — отказ есть, но непонятно, только здесь или навсегда (тогда спроси в message); "
            "resume — преподаватель просит снова предлагать спорное предпочтение"
        )
    )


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
    skipped_preferences: list[SkippedPreferenceOut] = Field(
        default_factory=list,
        description="Предпочтения из teacher_preferences, которые в этом задании не применены, с причиной",
    )
    preference_feedback: list[PreferenceFeedbackOut] = Field(
        default_factory=list,
        description="Только если преподаватель в этом сообщении отказался от предпочтения профиля или уточнил отказ",
    )


class PreferenceFitOut(BaseModel):
    ref: str = Field(description="ref предпочтения из teacher_preferences")
    applies: bool = Field(description="Подходит ли предпочтение к этому заданию")
    operation: str | None = Field(
        default=None, description="Операция этого задания из методички, черновика или сообщения, к которой оно подходит"
    )
    check_means: str | None = Field(
        default=None,
        description="Чем в этом задании можно выполнить проверку (запрос, экран, список); null, если способа нет",
    )
    requires_state_change: bool = Field(
        default=False, description="Предпочтение имеет смысл только для операций, которые изменяют данные"
    )
    operation_changes_state: bool = Field(
        default=False,
        description="Создаёт, изменяет или удаляет ли данные операция из operation (запись, регистрация, бронь — да)",
    )
    reason: str = ""


class PreferenceSelectionOut(BaseModel):
    """Какие предпочтения профиля уместны в этом задании."""

    changes_state: bool = Field(
        description="Есть ли в задании операции, которые создают, изменяют или удаляют данные (не только чтение)"
    )
    items: list[PreferenceFitOut] = Field(
        default_factory=list, description="Оценка каждого предпочтения из teacher_preferences, по элементу на ref"
    )
