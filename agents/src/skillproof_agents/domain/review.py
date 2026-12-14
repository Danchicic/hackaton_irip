"""Review verdict rules."""

from dataclasses import dataclass, field
from enum import StrEnum


class RequirementStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    NOT_CHECKED = "not_checked"


@dataclass(slots=True)
class RequirementVerdict:
    requirement_id: str
    status: RequirementStatus
    explanation: str
    evidence_ids: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    # True when the requirement stayed unchecked because a tool or sandbox failed.
    tool_failure: bool = False


NO_EVIDENCE_EXPLANATION = "Нет подтверждений из инструментов этого запуска, требование не засчитано."


def enforce_evidence(verdict: RequirementVerdict, valid_evidence_ids: set[str]) -> RequirementVerdict:
    """Drop foreign evidence ids; a requirement without evidence cannot be `passed`."""
    kept = [eid for eid in verdict.evidence_ids if eid in valid_evidence_ids]
    status = verdict.status
    explanation = verdict.explanation
    if status is RequirementStatus.PASSED and not kept:
        status = RequirementStatus.NOT_CHECKED
        explanation = f"{explanation} {NO_EVIDENCE_EXPLANATION}".strip()
    return RequirementVerdict(
        requirement_id=verdict.requirement_id,
        status=status,
        explanation=explanation,
        evidence_ids=kept,
        assumptions=list(verdict.assumptions),
        tool_failure=verdict.tool_failure,
    )
