import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from skillproof.application.dto.common import PersonRef
from skillproof.application.dto.submissions import (
    GradeDTO,
    PipelineDTO,
    PipelineStageDTO,
    StudentAssignmentDTO,
    StudentAssignmentRow,
    StudentAttemptBrief,
    StudentAttemptDTO,
    StudentDisciplineAssignments,
    StudentDisciplineCard,
    StudentFeedback,
    StudentIndividualQuestion,
    StudentQuestion,
    StudentRequirement,
    StudentSubmissionBrief,
    StudentSubmissionDTO,
)
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.queries import StudentQueries
from skillproof.config import Settings
from skillproof.domain.assignments import rules as assignment_rules
from skillproof.domain.assignments.entities import FeedbackMode, QuestionKind
from skillproof.domain.common.errors import NotFoundError
from skillproof.domain.reviews import rules as review_rules
from skillproof.domain.reviews.entities import RequirementResultStatus
from skillproof.domain.submissions import rules
from skillproof.domain.submissions.entities import AttemptStatus, PipelineRunStatus
from skillproof.infrastructure.db import tables as t
from skillproof.infrastructure.db.queries.common import file_infos, named


class SqlStudentQueries(StudentQueries):
    """Student read models. Only student DTOs: no reference answers, reports or hidden items."""

    def __init__(self, session: AsyncSession, clock: Clock, settings: Settings) -> None:
        self._session = session
        self._clock = clock
        self._settings = settings

    async def _student_group(self, student_id: uuid.UUID) -> Any:
        u, g = t.users.c, t.groups.c
        row = (
            await self._session.execute(
                select(g.id, g.name).select_from(t.users.join(t.groups, g.id == u.group_id)).where(u.id == student_id)
            )
        ).first()
        if row is None:
            raise NotFoundError("student.group.not_found", "Студент не состоит в группе")
        return row

    def _assignments_stmt(self, student_id: uuid.UUID, group_id: uuid.UUID) -> Any:
        """Published assignments of the group with the student's current attempt, grade and last pipeline."""
        a, v, s, at, gr = t.assignments.c, t.assignment_versions.c, t.submissions.c, t.submission_attempts.c, t.grades.c
        pr = t.pipeline_runs.c
        last_run = (
            select(pr.attempt_id, pr.status)
            .ext(distinct_on(pr.attempt_id))
            .order_by(pr.attempt_id, pr.number.desc())
            .subquery("last_run")
        )
        return (
            select(
                a.id,
                a.discipline_id,
                a.teacher_id,
                v.title,
                v.deadline_at,
                v.submission_format,
                at.status.label("attempt_status"),
                at.submitted_at,
                at.number.label("attempt_number"),
                gr.value.label("grade"),
                last_run.c.status.label("pipeline_status"),
            )
            .select_from(
                t.assignments.join(t.assignment_versions, v.id == a.published_version_id)
                .outerjoin(t.submissions, (s.assignment_id == a.id) & (s.student_id == student_id))
                .outerjoin(t.submission_attempts, at.id == s.current_attempt_id)
                .outerjoin(t.grades, gr.attempt_id == at.id)
                .outerjoin(last_run, last_run.c.attempt_id == at.id)
            )
            .where(a.group_id == group_id, a.deleted_at.is_(None))
        )

    async def _teachers(self, group_id: uuid.UUID) -> dict[uuid.UUID, PersonRef]:
        tl, u = t.teaching_loads.c, t.users.c
        result: dict[uuid.UUID, PersonRef] = {}
        for row in await self._session.execute(
            select(tl.discipline_id, u.id, u.full_name, u.short_name)
            .select_from(t.teaching_loads.join(t.users, u.id == tl.teacher_id))
            .where(tl.group_id == group_id)
            .order_by(tl.created_at)
        ):
            result.setdefault(
                row.discipline_id, PersonRef(id=row.id, full_name=row.full_name, short_name=row.short_name)
            )
        return result

    async def disciplines(self, student_id: uuid.UUID) -> list[StudentDisciplineCard]:
        group = await self._student_group(student_id)
        teachers = await self._teachers(group.id)
        d = t.disciplines.c
        names = {
            row.id: row.name
            for row in await self._session.execute(select(d.id, d.name).where(d.id.in_(list(teachers))))
        }
        now = self._clock.now()
        stats: dict[uuid.UUID, dict[str, Any]] = {
            did: {"total": 0, "pending": 0, "missing": 0, "nearest": None} for did in teachers
        }
        for row in await self._session.execute(self._assignments_stmt(student_id, group.id)):
            item = stats.setdefault(row.discipline_id, {"total": 0, "pending": 0, "missing": 0, "nearest": None})
            item["total"] += 1
            if row.attempt_status is None:
                item["missing"] += 1
                if row.deadline_at > now:
                    item["pending"] += 1
                    if item["nearest"] is None or row.deadline_at < item["nearest"]:
                        item["nearest"] = row.deadline_at
        cards = []
        for did, item in stats.items():
            if did not in teachers:
                continue
            cards.append(
                StudentDisciplineCard(
                    id=did,
                    name=names.get(did, ""),
                    teacher=teachers[did],
                    pending_count=item["pending"],
                    total_count=item["total"],
                    nearest_deadline_at=item["nearest"],
                    all_submitted=item["total"] > 0 and item["missing"] == 0,
                )
            )
        return sorted(cards, key=lambda c: c.name)

    async def discipline_assignments(
        self, student_id: uuid.UUID, discipline_id: uuid.UUID
    ) -> StudentDisciplineAssignments:
        group = await self._student_group(student_id)
        teachers = await self._teachers(group.id)
        if discipline_id not in teachers:
            raise NotFoundError("discipline.not_found", "Предмет не найден")
        d = t.disciplines.c
        name = await self._session.scalar(select(d.name).where(d.id == discipline_id))
        a, v = t.assignments.c, t.assignment_versions.c
        stmt = (
            self._assignments_stmt(student_id, group.id)
            .where(a.discipline_id == discipline_id)
            .order_by(v.deadline_at.desc())
        )
        items = []
        for row in await self._session.execute(stmt):
            items.append(
                StudentAssignmentRow(
                    id=row.id,
                    title=row.title,
                    deadline_at=row.deadline_at,
                    deadline_date=assignment_rules.deadline_date_of(row.deadline_at, self._settings.app_timezone),
                    submission_format=row.submission_format,
                    status=rules.student_status(row.attempt_status, row.grade is not None),
                    pipeline_status=row.pipeline_status if row.submission_format.is_code else None,
                    grade=row.grade,
                )
            )
        return StudentDisciplineAssignments(
            discipline=named(discipline_id, name or ""),
            teacher=teachers[discipline_id],
            group=named(group.id, group.name),
            items=items,
        )

    async def _assignment_row(self, student_id: uuid.UUID, assignment_id: uuid.UUID) -> Any:
        group = await self._student_group(student_id)
        a = t.assignments.c
        row = (
            await self._session.execute(self._assignments_stmt(student_id, group.id).where(a.id == assignment_id))
        ).first()
        if row is None:
            raise NotFoundError("assignment.not_found", "Работа не найдена")
        return row

    async def _published_version(self, assignment_id: uuid.UUID) -> Any:
        a, v = t.assignments.c, t.assignment_versions.c
        return (
            await self._session.execute(
                select(t.assignment_versions)
                .join(t.assignments, a.published_version_id == v.id)
                .where(a.id == assignment_id)
            )
        ).one()

    async def _open_questions(self, version_id: uuid.UUID) -> list[StudentQuestion]:
        q = t.questions.c
        rows = await self._session.execute(
            select(q.id, q.position, q.text)
            .where(q.version_id == version_id, q.kind == QuestionKind.OPEN)
            .order_by(q.position)
        )
        return [StudentQuestion(id=row.id, position=row.position, text=row.text) for row in rows]

    async def assignment(self, student_id: uuid.UUID, assignment_id: uuid.UUID) -> StudentAssignmentDTO:
        row = await self._assignment_row(student_id, assignment_id)
        version = await self._published_version(assignment_id)
        teachers = await self._teachers((await self._student_group(student_id)).id)
        u = t.users.c
        owner = (
            await self._session.execute(select(u.id, u.full_name, u.short_name).where(u.id == row.teacher_id))
        ).one()
        teacher = teachers.get(row.discipline_id) or PersonRef(
            id=owner.id, full_name=owner.full_name, short_name=owner.short_name
        )
        d = t.disciplines.c
        discipline_name = await self._session.scalar(select(d.name).where(d.id == row.discipline_id))
        files = await file_infos(self._session, [version.methodology_file_id])
        req = t.requirements.c
        requirements = [
            StudentRequirement(id=r.id, position=r.position, text=r.text)
            for r in await self._session.execute(
                select(req.id, req.position, req.text).where(req.version_id == version.id).order_by(req.position)
            )
        ]
        now = self._clock.now()
        has_submission = row.attempt_status is not None
        return StudentAssignmentDTO(
            id=row.id,
            title=version.title,
            discipline=named(row.discipline_id, discipline_name or ""),
            teacher=teacher,
            deadline_at=version.deadline_at,
            deadline_date=assignment_rules.deadline_date_of(version.deadline_at, self._settings.app_timezone),
            seconds_left=max(0, int((version.deadline_at - now).total_seconds())),
            submission_format=version.submission_format,
            methodology=files.get(version.methodology_file_id) if version.methodology_file_id else None,
            requirements=requirements,
            open_pool_visible=version.open_pool_visible,
            open_questions=await self._open_questions(version.id) if version.open_pool_visible else [],
            status=rules.student_status(row.attempt_status, row.grade is not None),
            submission=(
                StudentSubmissionBrief(
                    status=rules.student_status(row.attempt_status, row.grade is not None),
                    submitted_at=row.submitted_at,
                    attempt_number=row.attempt_number,
                )
                if has_submission
                else None
            ),
            can_submit=rules.can_submit(version.deadline_at, now, has_submission),
        )

    async def submission(self, student_id: uuid.UUID, assignment_id: uuid.UUID) -> StudentSubmissionDTO:
        row = await self._assignment_row(student_id, assignment_id)
        if row.attempt_status is None:
            raise NotFoundError("submission.not_found", "Работа ещё не сдана")
        s, at = t.submissions.c, t.submission_attempts.c
        submission_id = await self._session.scalar(
            select(s.id).where(s.assignment_id == assignment_id, s.student_id == student_id)
        )
        attempts = (
            await self._session.execute(
                select(t.submission_attempts).where(at.submission_id == submission_id).order_by(at.number.desc())
            )
        ).all()
        current = attempts[0]
        assert submission_id is not None
        version = await self._published_version(assignment_id)
        files = await file_infos(self._session, [current.file_id, current.archive_file_id])

        pipeline = None
        if current.kind.is_code:
            pr, st = t.pipeline_runs.c, t.pipeline_stages.c
            run = (
                await self._session.execute(
                    select(t.pipeline_runs).where(pr.attempt_id == current.id).order_by(pr.number.desc()).limit(1)
                )
            ).first()
            if run is not None:
                stages = [
                    PipelineStageDTO(
                        code=x.code,
                        position=x.position,
                        status=x.status,
                        duration_ms=x.duration_ms,
                        log_tail=x.log_tail,
                        error_excerpt=x.error_excerpt,
                    )
                    for x in await self._session.execute(
                        select(t.pipeline_stages).where(st.run_id == run.id).order_by(st.position)
                    )
                ]
                pipeline = PipelineDTO(
                    id=run.id,
                    number=run.number,
                    status=run.status,
                    started_at=run.started_at,
                    finished_at=run.finished_at,
                    can_rerun=current.status is AttemptStatus.DEPLOY_FAILED and run.status is PipelineRunStatus.FAILED,
                    stages=stages,
                )

        iq = t.individual_questions.c
        individual = [
            StudentIndividualQuestion(id=x.id, text=x.text)
            for x in await self._session.execute(
                select(iq.id, iq.text)
                .where(iq.attempt_id == current.id, iq.visible_to_student.is_(True))
                .order_by(iq.created_at, iq.id)
            )
        ]
        f, req = t.student_feedback_items.c, t.requirements.c
        feedback = [
            StudentFeedback(id=x.id, requirement_text=x.requirement_text, text=x.text)
            for x in await self._session.execute(
                select(f.id, req.text.label("requirement_text"), f.text)
                .select_from(t.student_feedback_items.outerjoin(t.requirements, req.id == f.requirement_id))
                .where(f.attempt_id == current.id, f.visible_to_student.is_(True))
                .order_by(req.position.nulls_last(), f.created_at)
            )
        ]
        gr = t.grades.c
        grades = {
            x.attempt_id: x
            for x in await self._session.execute(select(t.grades).where(gr.attempt_id.in_([a.id for a in attempts])))
        }
        grade_row = grades.get(current.id)
        rr, rres = t.review_runs.c, t.requirement_results.c
        review = (
            await self._session.execute(
                select(rr.id, rr.status).where(rr.attempt_id == current.id).order_by(rr.number.desc()).limit(1)
            )
        ).first()
        not_checked = 0
        if review is not None:
            not_checked = int(
                await self._session.scalar(
                    select(func.count()).where(
                        rres.review_run_id == review.id, rres.status == RequirementResultStatus.NOT_CHECKED
                    )
                )
                or 0
            )
        notice = review_rules.autocheck_notice(
            review.status if review is not None else None,
            not_checked,
            auto_feedback=version.feedback_mode is FeedbackMode.AUTO,
        )
        return StudentSubmissionDTO(
            id=submission_id,
            assignment_id=assignment_id,
            status=rules.student_status(current.status, grade_row is not None),
            attempt=StudentAttemptDTO(
                id=current.id,
                number=current.number,
                kind=current.kind,
                submitted_at=current.submitted_at,
                comment=current.comment,
                repo_url=current.repo_url,
                commit_sha=current.commit_sha,
                file=files.get(current.file_id) if current.file_id else None,
                archive=files.get(current.archive_file_id) if current.archive_file_id else None,
            ),
            pipeline=pipeline,
            general_questions=await self._open_questions(version.id) if version.open_pool_visible else [],
            individual_questions=individual,
            feedback=feedback,
            grade=(
                GradeDTO(value=grade_row.value, comment=grade_row.comment, graded_at=grade_row.graded_at)
                if grade_row
                else None
            ),
            attempts=[
                StudentAttemptBrief(
                    number=a.number,
                    submitted_at=a.submitted_at,
                    status=rules.student_status(a.status, a.id in grades),
                    grade=grades[a.id].value if a.id in grades else None,
                )
                for a in attempts
            ],
            can_resubmit=current.status is not AttemptStatus.DEPLOYING,
            autocheck_notice=notice,
        )
