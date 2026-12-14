"""Tools over service context: saved report, teacher memory, scenario drafts."""

from pydantic import Field

from skillproof_agents.application.tools.base import (
    ToolArgs,
    ToolContext,
    ToolFailure,
    ToolResultData,
    ToolSpec,
)


class ReportReadArgs(ToolArgs):
    requirement_id: str | None = None


async def report_read(ctx: ToolContext, args: ReportReadArgs) -> ToolResultData:
    if not ctx.report:
        return ToolResultData(result={"available": False, "message": "Отчёта проверки нет"})
    requirements = ctx.report.get("requirements", [])
    if args.requirement_id:
        requirements = [r for r in requirements if r.get("requirement_id") == args.requirement_id]
    return ToolResultData(
        result={
            "available": True,
            "review_run_id": ctx.report.get("run_id"),
            "requirements_passed": ctx.report.get("requirements_passed"),
            "requirements_total": ctx.report.get("requirements_total"),
            "requirements": requirements,
            "evidence": ctx.report.get("evidence", []),
        }
    )


class MemorySearchArgs(ToolArgs):
    query: str = Field(min_length=1, max_length=500)
    limit: int = Field(default=5, ge=1, le=10)


async def memory_search(ctx: ToolContext, args: MemorySearchArgs) -> ToolResultData:
    if ctx.memory_search is None:
        raise ToolFailure("Память преподавателя выключена")
    rules = await ctx.memory_search(args.query, args.limit)
    return ToolResultData(result={"rules": rules})


class DraftScenarioArgs(ToolArgs):
    title: str = Field(min_length=3, max_length=300)
    conditions: str = Field(min_length=1, max_length=2000)
    steps: list[str] = Field(min_length=1, max_length=20)
    expected: str = Field(min_length=1, max_length=2000)
    evidence_ids: list[str] = Field(min_length=1, max_length=20)


async def draft_scenario(ctx: ToolContext, args: DraftScenarioArgs) -> ToolResultData:
    if ctx.known_evidence_ids is None:
        raise ToolFailure("Нет выполненных проверок для черновика")
    known = await ctx.known_evidence_ids()
    unknown = [eid for eid in args.evidence_ids if eid not in known]
    if unknown:
        raise ToolFailure(f"Подтверждения не из этого диалога: {', '.join(unknown)}")
    draft = {
        "kind": "scenario",
        "title": args.title,
        "conditions": args.conditions,
        "steps": args.steps,
        "expected": args.expected,
        "evidence_ids": args.evidence_ids,
    }
    return ToolResultData(result={"draft_created": True, "title": args.title}, draft=draft)


REPORT_TOOL = ToolSpec(
    name="report_read",
    description="Сохранённый отчёт автопроверки этой сдачи (результаты по требованиям и подтверждения).",
    args_model=ReportReadArgs,
    handler=report_read,
)
MEMORY_TOOL = ToolSpec(
    name="memory_search",
    description="Семантический поиск по подтверждённым правилам преподавателя для этой дисциплины.",
    args_model=MemorySearchArgs,
    handler=memory_search,
)
SCENARIO_TOOL = ToolSpec(
    name="draft_scenario",
    description=(
        "Оформить выполненную проверку в черновик сценария: условия, шаги, ожидаемый результат "
        "и evidence_ids проверки. Сценарий утверждает преподаватель."
    ),
    args_model=DraftScenarioArgs,
    handler=draft_scenario,
)
