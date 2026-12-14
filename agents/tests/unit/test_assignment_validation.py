from skillproof_agents.application.dto import AssignmentDraft, DraftRequirement, RequirementSource
from skillproof_agents.application.graphs.assignment.schemas import AssignmentProposal, QuestionOut, RequirementOp
from skillproof_agents.application.graphs.assignment.validation import ValidationContext, validate_proposal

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
