import uuid
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from skillproof.application.detection.views import detection_view
from skillproof.application.dto.submissions import (
    AssignmentBrief,
    AttemptDTO,
    AttemptHistoryItem,
    FeedbackItemDTO,
    GradeDTO,
    IndividualQuestionDTO,
    IndividualQuestionsDTO,
    RequirementCheck,
    ReviewSummary,
    ScenarioCheck,
    StudentRef,
    SubmissionMetrics,
    TeacherQuestion,
    TeacherSubmissionDetail,
)
from skillproof.application.interfaces.queries import TeacherSubmissionQueries
from skillproof.config import Settings
from skillproof.domain.common.errors import NotFoundError
from skillproof.domain.reviews.entities import AgentRequestKind, RequirementResultStatus, RunStatus
from skillproof.domain.reviews.rules import similarity_level
from skillproof.infrastructure.db import tables as t
from skillproof.infrastructure.db.queries.common import TERMINAL_WITH_RESULT, file_infos, named


def review_summary(row: Any) -> ReviewSummary:
    return ReviewSummary(
        id=row.id,
        number=row.number,
        status=row.status,
        requirements_passed=row.requirements_passed,
        requirements_total=row.requirements_total,
        teacher_summary=row.teacher_summary,
        partial_reason=row.partial_reason,
        error=row.error,
        created_at=row.created_at,
        finished_at=row.finished_at,
    )


class SqlTeacherSubmissionQueries(TeacherSubmissionQueries):
    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        self._session = session
        self._settings = settings

    async def _context(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> Any:
        s, a, u, v, g, d = (
            t.submissions.c,
            t.assignments.c,
            t.users.c,
            t.assignment_versions.c,
            t.groups.c,
            t.disciplines.c,
        )
        row = (
            await self._session.execute(
                select(
                    s.id,
                    s.current_attempt_id,
                    a.id.label("assignment_id"),
                    v.title,
                    v.submission_format,
                    u.id.label("student_id"),
                    u.full_name,
                    g.id.label("group_id"),
                    g.name.label("group_name"),
                    d.id.label("discipline_id"),
                    d.name.label("discipline_name"),
                )
                .select_from(
                    t.submissions.join(t.assignments, a.id == s.assignment_id)
                    .join(t.assignment_versions, v.id == a.published_version_id)
                    .join(t.users, u.id == s.student_id)
                    .join(t.groups, g.id == a.group_id)
                    .join(t.disciplines, d.id == a.discipline_id)
                )
                .where(s.id == submission_id, a.teacher_id == teacher_id, a.deleted_at.is_(None))
            )
        ).first()
        if row is None or row.current_attempt_id is None:
            raise NotFoundError("submission.not_found", "Сдача не найдена")
        return row

    async def _attempt(self, attempt_id: uuid.UUID) -> Any:
        return (
            await self._session.execute(select(t.submission_attempts).where(t.submission_attempts.c.id == attempt_id))
        ).one()

    def _attempt_dto(self, row: Any, files: dict[uuid.UUID, Any]) -> AttemptDTO:
        return AttemptDTO(
            id=row.id,
            number=row.number,
            kind=row.kind,
            status=row.status,
            submitted_at=row.submitted_at,
            repo_url=row.repo_url,
            commit_sha=row.commit_sha,
            comment=row.comment,
            file=files.get(row.file_id) if row.file_id else None,
            archive=files.get(row.archive_file_id) if row.archive_file_id else None,
        )

    async def _grade(self, attempt_id: uuid.UUID) -> GradeDTO | None:
        gr = t.grades.c
        row = (
            await self._session.execute(select(gr.value, gr.comment, gr.graded_at).where(gr.attempt_id == attempt_id))
        ).first()
        return GradeDTO(value=row.value, comment=row.comment, graded_at=row.graded_at) if row else None

    async def detail(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> TeacherSubmissionDetail:
        ctx = await self._context(teacher_id, submission_id)
        attempt = await self._attempt(ctx.current_attempt_id)
        files = await file_infos(self._session, [attempt.file_id, attempt.archive_file_id])
        r = t.review_runs.c
        latest = (
            await self._session.execute(
                select(t.review_runs).where(r.attempt_id == attempt.id).order_by(r.number.desc()).limit(1)
            )
        ).first()
        with_result = (
            await self._session.execute(
                select(t.review_runs)
                .where(r.attempt_id == attempt.id, r.status.in_(TERMINAL_WITH_RESULT))
                .order_by(r.number.desc())
                .limit(1)
            )
        ).first()
        results: dict[uuid.UUID, Any] = {}
        if with_result is not None:
            rr = t.requirement_results.c
            for row in await self._session.execute(
                select(t.requirement_results).where(rr.review_run_id == with_result.id)
            ):
                results[row.requirement_id] = row
        req = t.requirements.c
        requirements = []
        for row in await self._session.execute(
            select(req.id, req.position, req.text)
            .where(req.version_id == attempt.assignment_version_id)
            .order_by(req.position)
        ):
            res = results.get(row.id)
            requirements.append(
                RequirementCheck(
                    requirement_id=row.id,
                    position=row.position,
                    text=row.text,
                    status=res.status if res else None,
                    explanation=res.explanation if res else None,
                    evidence=list(res.evidence or []) if res else [],
                )
            )
        sim = t.similarity_results.c
        score = await self._session.scalar(select(sim.score).where(sim.attempt_id == attempt.id))
        det = t.ai_detections.c
        detection_row = (
            await self._session.execute(select(t.ai_detections).where(det.attempt_id == attempt.id))
        ).first()
        has_input = attempt.archive_file_id is not None if attempt.kind.is_code else attempt.file_id is not None
        ai_detection = detection_view(
            detection_row, submission_format=attempt.kind, has_input=has_input, settings=self._settings
        )
        sb = t.sandboxes.c
        sandbox_status = await self._session.scalar(
            select(sb.status).where(sb.attempt_id == attempt.id).order_by(sb.created_at.desc()).limit(1)
        )
        chat_id = await self._session.scalar(
            select(t.agent_chats.c.id).where(t.agent_chats.c.attempt_id == attempt.id).limit(1)
        )
        attempts_count = await self._session.scalar(
            select(t.submission_attempts.c.number)
            .where(t.submission_attempts.c.submission_id == ctx.id)
            .order_by(t.submission_attempts.c.number.desc())
            .limit(1)
        )
        return TeacherSubmissionDetail(
            id=ctx.id,
            assignment=AssignmentBrief(
                id=ctx.assignment_id,
                title=ctx.title,
                submission_format=ctx.submission_format,
                discipline=named(ctx.discipline_id, ctx.discipline_name),
                group=named(ctx.group_id, ctx.group_name),
            ),
            student=StudentRef(id=ctx.student_id, full_name=ctx.full_name),
            attempt=self._attempt_dto(attempt, files),
            attempts_count=int(attempts_count or 1),
            metrics=SubmissionMetrics(
                similarity_percent=round(score * 100) if score is not None else None,
                similarity_level=(
                    similarity_level(score, self._settings.similarity_moderate, self._settings.similarity_high)
                    if score is not None
                    else None
                ),
                ai_generation_percent=ai_detection.percent,
                ai_generation_status=str(ai_detection.status),
                requirements_passed=with_result.requirements_passed if with_result else None,
                requirements_total=with_result.requirements_total if with_result else None,
            ),
            review=review_summary(latest) if latest else None,
            requirements=requirements,
            sandbox_status=sandbox_status,
            chat_id=chat_id,
            grade=await self._grade(attempt.id),
            ai_detection=ai_detection,
            scenarios=_scenario_checks(with_result.report if with_result else None),
        )

    async def attempts(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> list[AttemptHistoryItem]:
        ctx = await self._context(teacher_id, submission_id)
        at = t.submission_attempts.c
        rows = (
            await self._session.execute(
                select(t.submission_attempts).where(at.submission_id == ctx.id).order_by(at.number.desc())
            )
        ).all()
        files = await file_infos(self._session, [r.file_id for r in rows])
        r = t.review_runs.c
        reviews: dict[uuid.UUID, Any] = {}
        for row in await self._session.execute(
            select(t.review_runs)
            .where(r.attempt_id.in_([a.id for a in rows]))
            .ext(distinct_on(r.attempt_id))
            .order_by(r.attempt_id, r.number.desc())
        ):
            reviews[row.attempt_id] = row
        gr = t.grades.c
        grades = {
            row.attempt_id: GradeDTO(value=row.value, comment=row.comment, graded_at=row.graded_at)
            for row in await self._session.execute(select(t.grades).where(gr.attempt_id.in_([a.id for a in rows])))
        }
        return [
            AttemptHistoryItem(
                id=a.id,
                number=a.number,
                kind=a.kind,
                status=a.status,
                submitted_at=a.submitted_at,
                repo_url=a.repo_url,
                commit_sha=a.commit_sha,
                file=files.get(a.file_id) if a.file_id else None,
                review=review_summary(reviews[a.id]) if a.id in reviews else None,
                grade=grades.get(a.id),
            )
            for a in rows
        ]

    async def questions(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> list[TeacherQuestion]:
        ctx = await self._context(teacher_id, submission_id)
        attempt = await self._attempt(ctx.current_attempt_id)
        q = t.questions.c
        rows = await self._session.execute(
            select(t.questions).where(q.version_id == attempt.assignment_version_id).order_by(q.kind.desc(), q.position)
        )
        return [
            TeacherQuestion(
                id=row.id,
                kind=row.kind,
                position=row.position,
                text=row.text,
                options=row.options,
                correct_option=row.correct_option,
                reference_answer=row.reference_answer,
            )
            for row in rows
        ]

    async def individual_questions(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> IndividualQuestionsDTO:
        ctx = await self._context(teacher_id, submission_id)
        iq = t.individual_questions.c
        rows = await self._session.execute(
            select(t.individual_questions).where(iq.attempt_id == ctx.current_attempt_id).order_by(iq.created_at, iq.id)
        )
        ar = t.agent_requests.c
        generating = bool(
            await self._session.scalar(
                select(
                    exists().where(
                        ar.attempt_id == ctx.current_attempt_id,
                        ar.kind == AgentRequestKind.INDIVIDUAL_QUESTIONS,
                        ar.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
                    )
                )
            )
        )
        return IndividualQuestionsDTO(
            items=[
                IndividualQuestionDTO(
                    id=row.id,
                    text=row.text,
                    basis=row.basis,
                    reference_answer=row.reference_answer,
                    visible_to_student=row.visible_to_student,
                    edited_at=row.edited_at,
                    created_at=row.created_at,
                )
                for row in rows
            ],
            generating=generating,
        )

    async def feedback(self, teacher_id: uuid.UUID, submission_id: uuid.UUID) -> list[FeedbackItemDTO]:
        ctx = await self._context(teacher_id, submission_id)
        f, req = t.student_feedback_items.c, t.requirements.c
        rows = await self._session.execute(
            select(
                f.id, f.requirement_id, req.text.label("requirement_text"), f.text, f.visible_to_student, f.edited_at
            )
            .select_from(t.student_feedback_items.outerjoin(t.requirements, req.id == f.requirement_id))
            .where(f.attempt_id == ctx.current_attempt_id)
            .order_by(req.position.nulls_last(), f.created_at)
        )
        return [
            FeedbackItemDTO(
                id=row.id,
                requirement_id=row.requirement_id,
                requirement_text=row.requirement_text,
                text=row.text,
                visible_to_student=row.visible_to_student,
                edited_at=row.edited_at,
            )
            for row in rows
        ]


def _scenario_checks(report: dict[str, Any] | None) -> list[ScenarioCheck]:
    """Approved scenarios run by the review: results and their evidence come from the stored report."""
    if not report:
        return []
    evidence = {str(e.get("id")): e for e in report.get("evidence") or [] if isinstance(e, dict)}
    checks = []
    for item in report.get("scenarios") or []:
        if not isinstance(item, dict):
            continue
        try:
            status = RequirementResultStatus(str(item.get("status")))
        except ValueError:
            status = RequirementResultStatus.NOT_CHECKED
        try:
            scenario_id: uuid.UUID | None = uuid.UUID(str(item.get("scenario_id")))
        except ValueError:
            scenario_id = None
        checks.append(
            ScenarioCheck(
                scenario_id=scenario_id,
                title=str(item.get("title") or ""),
                status=status,
                explanation=item.get("explanation"),
                evidence=[evidence.get(str(eid), {"id": str(eid)}) for eid in item.get("evidence_ids") or []],
            )
        )
    return checks
