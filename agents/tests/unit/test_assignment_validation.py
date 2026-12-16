from skillproof_agents.application.dto import AssignmentDraft, DraftRequirement, RequirementSource
from skillproof_agents.application.graphs.assignment.schemas import AssignmentProposal, QuestionOut, RequirementOp
from skillproof_agents.application.graphs.assignment.validation import (
    ValidationContext,
    normalize_proposal,
    validate_proposal,
)

MANUAL = DraftRequirement(
    id="req-2",
    text="Возвращать 400 при некорректном email",
    sources=[RequirementSource(kind="manual")],
    updated_by="teacher",
)
AUTO = DraftRequirement(id="req-1", text="Возвращать 201 при регистрации", sources=[], updated_by="agent")


def ctx(text: str, **kw: object) -> ValidationContext:
    base: dict[str, object] = {
        "mode": "message",
        "draft": AssignmentDraft(requirements=[AUTO, MANUAL]),
        "teacher_text": text,
        "message_ref": "message:m1",
        "methodology_enabled": True,
        "memory_enabled": False,
        "outline_ids": {"s1"},
    }
    base.update(kw)
    return ValidationContext(**base)  # type: ignore[arg-type]


def test_manual_requirement_changes_only_on_explicit_request() -> None:
    proposal = AssignmentProposal(
        message="ok", requirement_ops=[RequirementOp(op="update", requirement_id="req-2", text="Новый текст")]
    )
    assert validate_proposal(proposal, ctx("Добавь требования из методички"))
    assert validate_proposal(proposal, ctx("Измени требование 2: новый текст")) == []


def test_sources_must_exist_and_respect_switches() -> None:
    proposal = AssignmentProposal(
        message="ok",
        requirement_ops=[
            RequirementOp(op="add", text="A", sources=[{"kind": "methodology", "ref": "s9"}]),
            RequirementOp(op="add", text="B", sources=[{"kind": "memory", "ref": "rule-1"}]),
        ],
    )
    errors = validate_proposal(proposal, ctx("x"))
    assert any("s9" in e for e in errors)
    assert any("память выключена" in e for e in errors)


def test_closed_question_correct_option_must_be_among_options() -> None:
    bad = QuestionOut(kind="closed", text="?", options=["201", "409"], correct_option="500", reference_answer="r")
    proposal = AssignmentProposal(message="q", questions=[bad])
    errors = validate_proposal(proposal, ctx("x", mode="questions", question_kind="closed", question_count=3))
    assert any("верный вариант" in e for e in errors)


def _rule_ctx(**kw: object) -> ValidationContext:
    return ctx(
        "Сформируй требования по методичке",
        memory_enabled=True,
        memory_rule_ids={"m1"},
        memory_rule_texts={"m1": "Ответы API не содержат хеш пароля"},
        rules_to_cover={"m1"},
        outline_labels={"s1": "Методичка: 3. Требования, стр. 1"},
        **kw,
    )


def test_every_loaded_discipline_rule_must_be_cited_or_skipped_with_reason() -> None:
    from skillproof_agents.application.graphs.assignment.schemas import SkippedRuleOut

    only_methodology = AssignmentProposal(
        message="ok",
        requirement_ops=[
            RequirementOp(op="add", text="201 при регистрации", sources=[{"kind": "methodology", "ref": "s1"}])
        ],
    )
    errors = validate_proposal(only_methodology, _rule_ctx())
    assert any("m1" in e and "не учтено" in e for e in errors)

    cited = AssignmentProposal(
        message="ok",
        requirement_ops=[RequirementOp(op="add", text="Нет хеша в ответах", sources=[{"kind": "memory", "ref": "m1"}])],
    )
    assert validate_proposal(cited, _rule_ctx()) == []

    skipped = AssignmentProposal(message="ok", skipped_rules=[SkippedRuleOut(rule_id="m1", reason="в задании нет API")])
    assert validate_proposal(skipped, _rule_ctx()) == []


def test_source_labels_come_from_outline_and_rule_text_not_from_the_model() -> None:
    from skillproof_agents.application.graphs.assignment.validation import normalize_proposal

    proposal = AssignmentProposal(
        message="ok",
        requirement_ops=[
            RequirementOp(
                op="add",
                text="X",
                sources=[{"kind": "methodology", "ref": "s1", "label": "что угодно"}, {"kind": "memory", "ref": "m1"}],
            )
        ],
    )
    labels = [s.label for s in normalize_proposal(proposal, _rule_ctx()).requirement_ops[0].sources]
    assert labels == ["Методичка: 3. Требования, стр. 1", "Правило дисциплины: «Ответы API не содержат хеш пароля»"]


def test_update_at_teacher_request_keeps_sources_and_records_the_message() -> None:
    from skillproof_agents.application.graphs.assignment.validation import normalize_proposal

    stored = DraftRequirement(
        id="req-3",
        text="GET /users возвращает список пользователей",
        check_hint="Запросить GET /users",
        sources=[
            RequirementSource(kind="methodology", ref="s1", label="Методичка: 3. Требования, стр. 1"),
            RequirementSource(kind="chat", ref="message:m0"),
        ],
        updated_by="agent",
    )
    context = ctx("Сравни список до и после повторной регистрации", draft=AssignmentDraft(requirements=[stored]))
    proposal = AssignmentProposal(
        message="ok",
        requirement_ops=[RequirementOp(op="update", requirement_id="req-3", check_hint="Сравнить список до и после")],
    )
    normalize_proposal(proposal, context)
    (op,) = proposal.requirement_ops
    assert op.text == stored.text  # the backend applies an update only with text
    assert [(s.kind, s.ref) for s in op.sources] == [
        ("methodology", "s1"),
        ("chat", "message:m0"),
        ("chat", "message:m1"),
    ]
    assert op.sources[-1].label == "Чат: «Сравни список до и после повторной регистрации»"
    # The model names only the new source: the stored ones stay.
    replaced = AssignmentProposal(
        message="ok",
        requirement_ops=[
            RequirementOp(
                op="update",
                requirement_id="req-3",
                text="GET /users после 409 показывает прежний список",
                sources=[{"kind": "chat", "label": "Проверка сохранения списка"}],
            )
        ],
    )
    normalize_proposal(replaced, context)
    assert [(s.kind, s.ref) for s in replaced.requirement_ops[0].sources] == [
        ("methodology", "s1"),
        ("chat", "message:m0"),
        ("chat", "message:m1"),
    ]
    assert replaced.requirement_ops[0].sources[-1].label.startswith("Чат: «")
    # Sources carried over from earlier turns are not re-validated against this turn.
    assert validate_proposal(proposal, context) == []


def test_profile_caption_explains_the_application_even_when_the_model_omits_it() -> None:
    ref = "preference:p1@2"
    proposal = AssignmentProposal(
        message="ok",
        requirement_ops=[
            RequirementOp(
                op="add",
                text="Повторная регистрация с тем же email возвращает 409",
                check_hint="Сравнить список пользователей до и после отказа.",
                sources=[{"kind": "profile", "ref": ref}],
            ),
            RequirementOp(
                op="add",
                text="Отказ в записи не меняет список участников",
                sources=[{"kind": "profile", "ref": ref, "label": "сравнить участников до и после"}],
            ),
        ],
    )
    context = ctx("Сформируй требования", memory_enabled=True, preferences={ref: ("Проверять сохранность данных", 2)})
    first, second = (op.sources[0].label for op in normalize_proposal(proposal, context).requirement_ops)
    assert first == (
        "Ваш подход, подтверждённый в 2 заданиях: Проверять сохранность данных."
        " Здесь: Сравнить список пользователей до и после отказа"
    )
    assert second is not None and second.endswith(" Здесь: сравнить участников до и после")


def test_offered_preference_must_be_applied_or_skipped_with_a_reason() -> None:
    ref = "preference:p1@2"
    context = ctx("Сформируй требования", memory_enabled=True, preferences={ref: ("Проверять сохранность данных", 2)})
    add = RequirementOp(op="add", text="Запись возвращает 201", sources=[{"kind": "methodology", "ref": "s1"}])
    forgotten = AssignmentProposal(message="ok", requirement_ops=[add])
    assert any("Предпочтение preference:p1@2" in e for e in validate_proposal(forgotten, context))

    applied = AssignmentProposal(
        message="ok",
        requirement_ops=[
            RequirementOp(op="add", text="Отказ не меняет список", sources=[{"kind": "profile", "ref": ref}])
        ],
    )
    assert validate_proposal(applied, context) == []

    skipped = forgotten.model_copy(update={"skipped_preferences": [{"ref": ref, "reason": "нет операции отказа"}]})
    assert validate_proposal(AssignmentProposal.model_validate(skipped.model_dump()), context) == []

    # A reply without requirement changes (e.g. an answer to a question) is not forced to apply it.
    assert validate_proposal(AssignmentProposal(message="ответ"), context) == []


def test_preference_matched_to_an_operation_and_a_check_cannot_be_skipped() -> None:
    ref = "preference:p1@2"
    context = ctx(
        "Сформируй требования",
        memory_enabled=True,
        preferences={ref: ("Проверять сохранность данных после отказа", 2)},
        applicable_preferences={ref},
    )
    add = RequirementOp(op="add", text="Запись возвращает 201", sources=[{"kind": "methodology", "ref": "s1"}])
    skipped = AssignmentProposal.model_validate(
        {
            "message": "ok",
            "requirement_ops": [add.model_dump()],
            "skipped_preferences": [{"ref": ref, "reason": "не нужно"}],
        }
    )
    errors = validate_proposal(skipped, context)
    assert any("подходит к этому заданию" in e for e in errors)

    applied = AssignmentProposal(
        message="ok",
        requirement_ops=[
            RequirementOp(op="add", text="Отказ не меняет список", sources=[{"kind": "profile", "ref": ref}])
        ],
    )
    assert validate_proposal(applied, context) == []
