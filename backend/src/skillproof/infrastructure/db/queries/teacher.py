import uuid
from typing import Any

from sqlalchemy import Integer, case, cast, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from skillproof.application.detection.views import NOT_CHECKED
from skillproof.application.dto.assignments import (
    AssignmentCounters,
    AssignmentDraftDTO,
    AssignmentListFilter,
    CourseNode,
    DisciplineWithGroups,
    InstituteNode,
    QuestionDTO,
    RequirementDTO,
    RequirementSourceDTO,
    ScenarioDTO,
    StatusOption,
    TeacherAssignmentDetail,
    TeacherAssignmentPage,
    TeacherAssignmentRow,
    TeacherFilters,
    TeachingLoadDTO,
)
from skillproof.application.dto.common import GroupWithCount
from skillproof.application.dto.submissions import (
    SimilarityPairDTO,
    SimilarityReportDTO,
    SimilaritySide,
    StudentRef,
    SubmissionRow,
    SubmissionRowsPage,
    SubmissionSortSpec,
)
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.queries import TeacherAssignmentQueries
from skillproof.config import Settings
from skillproof.domain.assignments import rules
from skillproof.domain.assignments.entities import AssignmentStatus, VersionStatus
from skillproof.domain.common.errors import NotFoundError
from skillproof.domain.identity.entities import Role
from skillproof.domain.reviews.rules import similarity_level
from skillproof.infrastructure.db import tables as t
from skillproof.infrastructure.db.queries.common import (
    current_semester,
    file_infos,
    latest_result_subquery,
    latest_review_subquery,
    named,
    students_count_subquery,
)

STATUS_LABELS = {
    AssignmentStatus.OPEN: "Идёт приём",
    AssignmentStatus.REVIEWING: "На проверке",
    AssignmentStatus.DONE: "Проверено",
}
STATUS_ORDER = {AssignmentStatus.OPEN: 0, AssignmentStatus.REVIEWING: 1, AssignmentStatus.DONE: 2}


def submission_counts_subquery() -> Any:
    s, g = t.submissions.c, t.grades.c
    return (
        select(
            s.assignment_id.label("assignment_id"),
            func.count(s.id).label("submitted"),
            func.count(g.id).label("graded"),
        )
        .select_from(t.submissions.outerjoin(t.grades, g.attempt_id == s.current_attempt_id))
        .where(s.current_attempt_id.is_not(None))
        .group_by(s.assignment_id)
        .subquery("submission_counts")
    )


class SqlTeacherAssignmentQueries(TeacherAssignmentQueries):
    def __init__(self, session: AsyncSession, clock: Clock, settings: Settings) -> None:
        self._session = session
        self._clock = clock
        self._settings = settings

    # --- 5.2 -------------------------------------------------------------------------------------

    async def list_assignments(self, flt: AssignmentListFilter) -> TeacherAssignmentPage:
        a, v, g, d = t.assignments.c, t.assignment_versions.c, t.groups.c, t.disciplines.c
        counts = submission_counts_subquery()
        students = students_count_subquery()
        now = self._clock.now()
        submitted = func.coalesce(counts.c.submitted, 0)
        graded = func.coalesce(counts.c.graded, 0)
        status = case(
            (v.deadline_at > now, literal(AssignmentStatus.OPEN.value)),
            (submitted > graded, literal(AssignmentStatus.REVIEWING.value)),
            else_=literal(AssignmentStatus.DONE.value),
        )
        semester = await current_semester(self._session)
        conditions: list[Any] = [a.teacher_id == flt.teacher_id, a.deleted_at.is_(None)]
        if semester is not None:
            conditions.append(a.semester_id == semester.id)
        if flt.q:
            pattern = f"%{flt.q.strip()}%"
            conditions.append(
                or_(
                    v.title.ilike(pattern),
                    g.name.ilike(pattern),
                    d.name.ilike(pattern),
                    func.word_similarity(flt.q, v.title) > 0.45,
                )
            )
        if flt.status is not None:
            conditions.append(status == flt.status.value)
        if flt.discipline_id is not None:
            conditions.append(a.discipline_id == flt.discipline_id)
        if flt.group_ids:
            conditions.append(a.group_id.in_(flt.group_ids))

        base = (
            t.assignments.join(t.assignment_versions, v.id == a.published_version_id)
            .join(t.groups, g.id == a.group_id)
            .join(t.disciplines, d.id == a.discipline_id)
            .outerjoin(counts, counts.c.assignment_id == a.id)
            .outerjoin(students, students.c.group_id == a.group_id)
        )
        total = int(await self._session.scalar(select(func.count()).select_from(base).where(*conditions)) or 0)
        items: list[TeacherAssignmentRow] = []
        if flt.limit > 0:
            status_rank = case(
                (status == AssignmentStatus.OPEN.value, 0), (status == AssignmentStatus.REVIEWING.value, 1), else_=2
            )
            sort_columns: dict[str, Any] = {
                "title": v.title,
                "group": g.name,
                "discipline": d.name,
                "created_at": a.created_at,
                "deadline": v.deadline_at,
                "submitted": submitted,
                "status": status_rank,
            }
            column = sort_columns.get(flt.sort, a.created_at)
            primary = column.desc() if flt.order == "desc" else column.asc()
            stmt = (
                select(
                    a.id,
                    v.title,
                    g.id.label("group_id"),
                    g.name.label("group_name"),
                    d.id.label("discipline_id"),
                    d.name.label("discipline_name"),
                    a.created_at,
                    v.deadline_at,
                    submitted.label("submitted"),
                    func.coalesce(students.c.students_count, 0).label("students"),
                    status.label("status"),
                )
                .select_from(base)
                .where(*conditions)
                .order_by(primary, a.created_at.desc(), a.id)
                .limit(flt.limit)
                .offset(flt.offset)
            )
            for row in await self._session.execute(stmt):
                items.append(
                    TeacherAssignmentRow(
                        id=row.id,
                        title=row.title,
                        group=named(row.group_id, row.group_name),
                        discipline=named(row.discipline_id, row.discipline_name),
                        created_at=row.created_at,
                        deadline_at=row.deadline_at,
                        deadline_date=rules.deadline_date_of(row.deadline_at, self._settings.app_timezone),
                        submitted_count=int(row.submitted),
                        total_students=int(row.students),
                        status=AssignmentStatus(row.status),
                    )
                )
        return TeacherAssignmentPage(items=items, total=total, semester=semester)

    async def filters(self, teacher_id: uuid.UUID) -> TeacherFilters:
        tl, d, g, c, i = t.teaching_loads.c, t.disciplines.c, t.groups.c, t.courses.c, t.institutes.c
        disciplines = [
            named(row.id, row.name)
            for row in await self._session.execute(
                select(d.id, d.name)
                .where(d.id.in_(select(tl.discipline_id).where(tl.teacher_id == teacher_id)))
                .order_by(d.name)
            )
        ]
        rows = await self._session.execute(
            select(
                i.id.label("iid"),
                i.code,
                i.name.label("iname"),
                c.id.label("cid"),
                c.number,
                g.id.label("gid"),
                g.name.label("gname"),
            )
            .select_from(t.groups.join(t.courses, c.id == g.course_id).join(t.institutes, i.id == c.institute_id))
            .where(g.id.in_(select(tl.group_id).where(tl.teacher_id == teacher_id)))
            .order_by(i.code, c.number, g.name)
        )
        institutes: dict[uuid.UUID, InstituteNode] = {}
        courses: dict[uuid.UUID, CourseNode] = {}
        for row in rows:
            institute = institutes.setdefault(
                row.iid, InstituteNode(id=row.iid, code=row.code, name=row.iname, courses=[])
            )
            if row.cid not in courses:
                courses[row.cid] = CourseNode(id=row.cid, number=row.number, groups=[])
                institute.courses.append(courses[row.cid])
            courses[row.cid].groups.append(named(row.gid, row.gname))
        statuses = [StatusOption(value=s, label=label) for s, label in STATUS_LABELS.items()]
        return TeacherFilters(statuses=statuses, disciplines=disciplines, institutes=list(institutes.values()))

    # --- 5.3 -------------------------------------------------------------------------------------

    async def teaching_load(self, teacher_id: uuid.UUID) -> TeachingLoadDTO:
        tl, d, g = t.teaching_loads.c, t.disciplines.c, t.groups.c
        students = students_count_subquery()
        semester = await current_semester(self._session)
        conditions: list[Any] = [tl.teacher_id == teacher_id]
        if semester is not None:
            conditions.append(tl.semester_id == semester.id)
        rows = await self._session.execute(
            select(
                d.id.label("did"),
                d.name.label("dname"),
                g.id.label("gid"),
                g.name.label("gname"),
                func.coalesce(students.c.students_count, 0).label("cnt"),
            )
            .select_from(
                t.teaching_loads.join(t.disciplines, d.id == tl.discipline_id)
                .join(t.groups, g.id == tl.group_id)
                .outerjoin(students, students.c.group_id == g.id)
            )
            .where(*conditions)
            .order_by(d.name, g.name)
        )
        result: dict[uuid.UUID, DisciplineWithGroups] = {}
        for row in rows:
            item = result.setdefault(row.did, DisciplineWithGroups(id=row.did, name=row.dname, groups=[]))
            if all(existing.id != row.gid for existing in item.groups):
                item.groups.append(GroupWithCount(id=row.gid, name=row.gname, students_count=int(row.cnt)))
        return TeachingLoadDTO(semester=semester, disciplines=list(result.values()))

    async def draft(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> AssignmentDraftDTO:
        assignment = await self._assignment_row(teacher_id, assignment_id)
        if assignment.draft_version_id is None:
            raise NotFoundError("assignment.draft.not_found", "Черновика нет")
        v = t.assignment_versions.c
        version = (
            await self._session.execute(select(t.assignment_versions).where(v.id == assignment.draft_version_id))
        ).one()
        files = await file_infos(self._session, [version.methodology_file_id, version.template_file_id])
        has_submissions = bool(
            await self._session.scalar(
                select(func.count())
                .select_from(t.submissions)
                .where(t.submissions.c.assignment_id == assignment_id, t.submissions.c.current_attempt_id.is_not(None))
            )
        )
        chat_id = await self._session.scalar(
            select(t.agent_chats.c.id).where(t.agent_chats.c.assignment_version_id == version.id).limit(1)
        )
        return AssignmentDraftDTO(
            assignment_id=assignment.id,
            version_id=version.id,
            version_number=version.number,
            is_published=assignment.published_version_id is not None,
            title=version.title,
            discipline=named(assignment.discipline_id, assignment.discipline_name),
            group=GroupWithCount(
                id=assignment.group_id, name=assignment.group_name, students_count=int(assignment.students)
            ),
            deadline_at=version.deadline_at,
            deadline_date=rules.deadline_date_of(version.deadline_at, self._settings.app_timezone),
            submission_format=version.submission_format,
            methodology=files.get(version.methodology_file_id) if version.methodology_file_id else None,
            template=files.get(version.template_file_id) if version.template_file_id else None,
            open_pool_visible=version.open_pool_visible,
            feedback_mode=version.feedback_mode,
            requirements=await self._requirements(version.id),
            questions=await self._questions(version.id),
            scenarios=await self._scenarios([version.id]),
            chat_id=chat_id,
            locked_fields=rules.locked_fields(assignment.published_version_id is not None and has_submissions),
            updated_at=version.updated_at,
        )

    # --- 5.4 -------------------------------------------------------------------------------------

    async def detail(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> TeacherAssignmentDetail:
        assignment = await self._assignment_row(teacher_id, assignment_id)
        if assignment.published_version_id is None:
            raise NotFoundError("assignment.not_published", "Работа ещё не опубликована")
        v = t.assignment_versions.c
        version = (
            await self._session.execute(select(t.assignment_versions).where(v.id == assignment.published_version_id))
        ).one()
        counts = submission_counts_subquery()
        row = (
            await self._session.execute(
                select(counts.c.submitted, counts.c.graded).where(counts.c.assignment_id == assignment_id)
            )
        ).first()
        submitted, graded = (int(row.submitted), int(row.graded)) if row else (0, 0)
        files = await file_infos(self._session, [version.methodology_file_id, version.template_file_id])
        return TeacherAssignmentDetail(
            id=assignment.id,
            title=version.title,
            discipline=named(assignment.discipline_id, assignment.discipline_name),
            group=GroupWithCount(
                id=assignment.group_id, name=assignment.group_name, students_count=int(assignment.students)
            ),
            deadline_at=version.deadline_at,
            deadline_date=rules.deadline_date_of(version.deadline_at, self._settings.app_timezone),
            submission_format=version.submission_format,
            status=rules.compute_status(version.deadline_at, self._clock.now(), submitted, graded),
            version_number=version.number,
            has_draft=assignment.draft_version_id is not None,
            open_pool_visible=version.open_pool_visible,
            feedback_mode=version.feedback_mode,
            methodology=files.get(version.methodology_file_id) if version.methodology_file_id else None,
            template=files.get(version.template_file_id) if version.template_file_id else None,
            version_id=version.id,
            requirements=await self._requirements(version.id),
            counters=AssignmentCounters(
                submitted=submitted,
                total_students=int(assignment.students),
                awaiting_grade=submitted - graded,
                graded=graded,
            ),
        )

    async def submissions(
        self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, sort: SubmissionSortSpec
    ) -> SubmissionRowsPage:
        assignment = await self._assignment_row(teacher_id, assignment_id)
        u, s, at, gr, sim = t.users.c, t.submissions.c, t.submission_attempts.c, t.grades.c, t.similarity_results.c
        det = t.ai_detections.c
        review = latest_review_subquery()
        result = latest_result_subquery()
        similarity_pct = cast(func.round(sim.score * 100), Integer)
        stmt = (
            select(
                u.id.label("student_id"),
                u.full_name,
                s.id.label("submission_id"),
                at.submitted_at,
                at.status.label("attempt_status"),
                review.c.status.label("review_status"),
                sim.score,
                similarity_pct.label("similarity_pct"),
                det.percent.label("ai_percent"),
                det.status.label("ai_status"),
                result.c.requirements_passed,
                result.c.requirements_total,
                gr.value.label("grade"),
            )
            .select_from(
                t.users.outerjoin(t.submissions, (s.student_id == u.id) & (s.assignment_id == assignment_id))
                .outerjoin(t.submission_attempts, at.id == s.current_attempt_id)
                .outerjoin(t.grades, gr.attempt_id == at.id)
                .outerjoin(t.similarity_results, sim.attempt_id == at.id)
                .outerjoin(t.ai_detections, det.attempt_id == at.id)
                .outerjoin(review, review.c.attempt_id == at.id)
                .outerjoin(result, result.c.attempt_id == at.id)
            )
            .where(u.group_id == assignment.group_id, u.role == Role.STUDENT, u.is_active.is_(True))
        )
        sort_columns: dict[str, Any] = {
            "student": u.full_name,
            "submitted_at": at.submitted_at,
            "similarity": sim.score,
            # Only done/partial rows carry a percent; everything else (and «not submitted») sorts last.
            "ai_generation": det.percent,
            "requirements": result.c.requirements_passed,
            "grade": gr.value,
            "status": at.status,
        }
        column = sort_columns.get(sort.sort, u.full_name)
        primary = column.desc().nulls_last() if sort.order == "desc" else column.asc().nulls_last()
        items = []
        for row in await self._session.execute(stmt.order_by(primary, u.full_name, u.id)):
            items.append(
                SubmissionRow(
                    student=StudentRef(id=row.student_id, full_name=row.full_name),
                    submission_id=row.submission_id if row.submitted_at else None,
                    submitted_at=row.submitted_at,
                    attempt_status=row.attempt_status,
                    review_status=row.review_status,
                    similarity_percent=row.similarity_pct,
                    similarity_level=(
                        similarity_level(row.score, self._settings.similarity_moderate, self._settings.similarity_high)
                        if row.score is not None
                        else None
                    ),
                    ai_generation_percent=row.ai_percent,
                    ai_generation_status=row.ai_status.value if row.ai_status else NOT_CHECKED,
                    requirements_passed=row.requirements_passed,
                    requirements_total=row.requirements_total,
                    grade=row.grade,
                )
            )
        return SubmissionRowsPage(items=items, total=len(items))

    async def scenarios(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> list[ScenarioDTO]:
        await self._assignment_row(teacher_id, assignment_id)
        v = t.assignment_versions.c
        version_ids = list(
            (
                await self._session.scalars(
                    select(v.id).where(v.assignment_id == assignment_id, v.status != VersionStatus.SUPERSEDED)
                )
            ).all()
        )
        return await self._scenarios(version_ids)

    async def similarity(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> SimilarityReportDTO:
        assignment = await self._assignment_row(teacher_id, assignment_id)
        s, at, u, sim = t.submissions.c, t.submission_attempts.c, t.users.c, t.similarity_results.c
        rows = (
            await self._session.execute(
                select(s.id.label("sid"), at.id.label("aid"), u.id.label("uid"), u.full_name, sim.matches)
                .select_from(
                    t.submissions.join(t.submission_attempts, at.id == s.current_attempt_id)
                    .join(t.users, u.id == s.student_id)
                    .outerjoin(t.similarity_results, sim.attempt_id == at.id)
                )
                .where(s.assignment_id == assignment_id)
            )
        ).all()
        sides = {
            row.aid: SimilaritySide(
                submission_id=row.sid, attempt_id=row.aid, student=StudentRef(row.uid, row.full_name)
            )
            for row in rows
        }
        best: dict[frozenset[uuid.UUID], SimilarityPairDTO] = {}
        for row in rows:
            for match in row.matches or []:
                other = _uuid_or_none(match.get("attempt_id"))
                if other is None or other not in sides or other == row.aid:
                    continue
                score = float(match.get("score") or 0)
                key = frozenset((row.aid, other))
                if key in best and best[key].percent >= round(score * 100):
                    continue
                best[key] = SimilarityPairDTO(
                    a=sides[row.aid],
                    b=sides[other],
                    percent=round(score * 100),
                    level=similarity_level(score, self._settings.similarity_moderate, self._settings.similarity_high),
                    fragments=[f for f in match.get("fragments") or [] if isinstance(f, dict) and "a" in f],
                )
        version_id = assignment.published_version_id or assignment.draft_version_id
        v = t.assignment_versions.c
        template = await self._session.scalar(select(v.template_file_id).where(v.id == version_id))
        pairs = sorted(best.values(), key=lambda p: p.percent, reverse=True)
        return SimilarityReportDTO(
            template_excluded=template is not None,
            compared=sum(1 for row in rows if row.matches is not None),
            pairs=pairs,
        )

    # --- helpers ---------------------------------------------------------------------------------

    async def _assignment_row(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> Any:
        a, g, d = t.assignments.c, t.groups.c, t.disciplines.c
        students = students_count_subquery()
        row = (
            await self._session.execute(
                select(
                    a.id,
                    a.published_version_id,
                    a.draft_version_id,
                    a.discipline_id,
                    d.name.label("discipline_name"),
                    a.group_id,
                    g.name.label("group_name"),
                    func.coalesce(students.c.students_count, 0).label("students"),
                )
                .select_from(
                    t.assignments.join(t.groups, g.id == a.group_id)
                    .join(t.disciplines, d.id == a.discipline_id)
                    .outerjoin(students, students.c.group_id == a.group_id)
                )
                .where(a.id == assignment_id, a.teacher_id == teacher_id, a.deleted_at.is_(None))
            )
        ).first()
        if row is None:
            raise NotFoundError("assignment.not_found", "Работа не найдена")
        return row

    async def _requirements(self, version_id: uuid.UUID) -> list[RequirementDTO]:
        r = t.requirements.c
        rows = await self._session.execute(
            select(t.requirements).where(r.version_id == version_id).order_by(r.position, r.id)
        )
        return [
            RequirementDTO(
                id=row.id,
                position=row.position,
                text=row.text,
                check_hint=row.check_hint,
                sources=[
                    RequirementSourceDTO(kind=str(src.get("kind")), label=src.get("label"), ref=src.get("ref"))
                    for src in row.sources or []
                ],
                updated_by=row.updated_by,
                updated_at=row.updated_at,
            )
            for row in rows
        ]

    async def _questions(self, version_id: uuid.UUID) -> list[QuestionDTO]:
        q = t.questions.c
        rows = await self._session.execute(
            select(t.questions).where(q.version_id == version_id).order_by(q.kind.desc(), q.position)
        )
        return [
            QuestionDTO(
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

    async def _scenarios(self, version_ids: list[uuid.UUID]) -> list[ScenarioDTO]:
        if not version_ids:
            return []
        c = t.check_scenarios.c
        rows = await self._session.execute(
            select(t.check_scenarios).where(c.version_id.in_(version_ids)).order_by(c.created_at)
        )
        return [
            ScenarioDTO(
                id=row.id,
                title=row.title,
                conditions=row.conditions,
                steps=list(row.steps or []),
                expected=row.expected,
                evidence_ids=list(row.evidence_ids or []),
                status=row.status,
                created_at=row.created_at,
            )
            for row in rows
        ]


def _uuid_or_none(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None
