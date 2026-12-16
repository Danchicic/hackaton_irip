"""Wizard (screens 2–5) and editing of a published assignment (screen 6a)."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime

import structlog

from skillproof.application.assignments.common import (
    has_source,
    load_assignment,
    load_draft,
    next_question_position,
    renumber_questions,
    renumber_requirements,
)
from skillproof.application.dto.assignments import (
    CreateAssignmentInput,
    PatchDraftInput,
    PatchQuestionInput,
    PatchRequirementInput,
    PublishResultDTO,
    QuestionInput,
    ReplaceDraftInput,
    RequirementInput,
)
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.tasks import SYNC_MEMORY_RULES, TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.config import Settings
from skillproof.domain.assignments import rules
from skillproof.domain.assignments.entities import (
    Assignment,
    AssignmentVersion,
    CheckScenario,
    LockableField,
    Question,
    Requirement,
    RequirementSourceKind,
    ScenarioStatus,
    UpdatedBy,
    VersionStatus,
)
from skillproof.domain.common.errors import ConflictError, NotFoundError, ValidationError
from skillproof.domain.common.files import FileKind

logger = structlog.get_logger()

MANUAL_SOURCE = {"kind": RequirementSourceKind.MANUAL.value, "label": "Ручная правка", "ref": None}


class AssignmentDraftService:
    def __init__(self, uow: UnitOfWork, tasks: TaskQueue, clock: Clock, settings: Settings) -> None:
        self._uow = uow
        self._tasks = tasks
        self._clock = clock
        self._settings = settings

    # --- assignment ------------------------------------------------------------------------------

    async def create(self, teacher_id: uuid.UUID, data: CreateAssignmentInput) -> uuid.UUID:
        title = rules.validate_title(data.title)
        await self._ensure_teaching_load(teacher_id, data.discipline_id, data.group_id)
        semester = await self._uow.semesters.get_current()
        if semester is None:
            raise ConflictError("semester.not_configured", "Текущий семестр не задан")
        deadline_at = self._deadline(data.deadline_date)
        await self._ensure_methodology(teacher_id, data.methodology_file_id)
        await self._ensure_template(teacher_id, data.template_file_id)

        assignment = Assignment(
            teacher_id=teacher_id,
            discipline_id=data.discipline_id,
            group_id=data.group_id,
            semester_id=semester.id,
        )
        version = AssignmentVersion(
            assignment_id=assignment.id,
            number=1,
            title=title,
            deadline_at=deadline_at,
            submission_format=data.submission_format,
            methodology_file_id=data.methodology_file_id,
            template_file_id=data.template_file_id,
            feedback_mode=data.feedback_mode,
        )
        self._uow.assignments.add(assignment)
        await self._uow.flush()
        self._uow.versions.add(version)
        await self._uow.flush()
        assignment.draft_version_id = version.id
        await self._uow.commit()
        logger.info("assignment_created", assignment_id=str(assignment.id))
        return assignment.id

    async def delete_assignment(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> None:
        assignment = await load_assignment(self._uow, teacher_id, assignment_id)
        if assignment.is_published:
            assignment.deleted_at = self._clock.now()
        else:
            await self._uow.assignments.delete(assignment)
        await self._uow.commit()
        logger.info("assignment_deleted", assignment_id=str(assignment_id), soft=assignment.is_published)

    # --- draft fields ----------------------------------------------------------------------------

    async def patch_draft(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, data: PatchDraftInput) -> None:
        assignment, version = await load_draft(self._uow, teacher_id, assignment_id)
        changed: set[LockableField] = set()
        if "discipline_id" in data.provided and data.discipline_id and data.discipline_id != assignment.discipline_id:
            changed.add(LockableField.DISCIPLINE)
        if "group_id" in data.provided and data.group_id and data.group_id != assignment.group_id:
            changed.add(LockableField.GROUP)
        if (
            "submission_format" in data.provided
            and data.submission_format
            and data.submission_format is not version.submission_format
        ):
            changed.add(LockableField.SUBMISSION_FORMAT)
        await self._check_locks(assignment, changed)

        if "title" in data.provided and data.title is not None:
            version.title = rules.validate_title(data.title)
        if changed & {LockableField.DISCIPLINE, LockableField.GROUP}:
            discipline_id = data.discipline_id or assignment.discipline_id
            group_id = data.group_id or assignment.group_id
            await self._ensure_teaching_load(teacher_id, discipline_id, group_id)
            assignment.discipline_id, assignment.group_id = discipline_id, group_id
        if LockableField.SUBMISSION_FORMAT in changed and data.submission_format is not None:
            version.submission_format = data.submission_format
        if "deadline_date" in data.provided and data.deadline_date is not None:
            version.deadline_at = self._deadline(data.deadline_date)
        if "methodology_file_id" in data.provided:
            await self._ensure_methodology(teacher_id, data.methodology_file_id)
            version.methodology_file_id = data.methodology_file_id
        if "template_file_id" in data.provided:
            await self._ensure_template(teacher_id, data.template_file_id)
            version.template_file_id = data.template_file_id
        if "open_pool_visible" in data.provided and data.open_pool_visible is not None:
            version.open_pool_visible = data.open_pool_visible
        if "feedback_mode" in data.provided and data.feedback_mode is not None:
            version.feedback_mode = data.feedback_mode
        version.updated_at = self._clock.now()
        await self._uow.commit()

    async def replace_draft(
        self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, data: ReplaceDraftInput
    ) -> PublishResultDTO | None:
        await self.patch_draft(
            teacher_id,
            assignment_id,
            PatchDraftInput(
                provided=frozenset(
                    {
                        "title",
                        "discipline_id",
                        "group_id",
                        "deadline_date",
                        "submission_format",
                        "methodology_file_id",
                        "template_file_id",
                        "open_pool_visible",
                        "feedback_mode",
                    }
                ),
                title=data.title,
                discipline_id=data.discipline_id,
                group_id=data.group_id,
                deadline_date=data.deadline_date,
                submission_format=data.submission_format,
                methodology_file_id=data.methodology_file_id,
                template_file_id=data.template_file_id,
                open_pool_visible=data.open_pool_visible,
                feedback_mode=data.feedback_mode,
            ),
        )
        _, version = await load_draft(self._uow, teacher_id, assignment_id)
        await self._sync_requirements(version, data.requirements)
        await self._sync_questions(version, data.questions)
        if not data.publish:
            await self._uow.commit()
            return None
        return await self.publish(teacher_id, assignment_id)

    async def discard_draft(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> None:
        assignment, version = await load_draft(self._uow, teacher_id, assignment_id)
        if not assignment.is_published:
            raise ConflictError("assignment.draft.initial", "Это первый черновик: отмените мастер удалением работы")
        assignment.draft_version_id = None
        await self._uow.flush()
        await self._uow.versions.delete(version)
        await self._uow.commit()

    async def open_edit_draft(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> None:
        assignment = await load_assignment(self._uow, teacher_id, assignment_id)
        if assignment.draft_version_id is not None:
            return
        if assignment.published_version_id is None:
            raise NotFoundError("assignment.draft.not_found", "Черновика нет")
        published = await self._uow.versions.get(assignment.published_version_id)
        assert published is not None
        draft = AssignmentVersion(
            assignment_id=assignment.id,
            number=await self._uow.versions.next_number(assignment.id),
            title=published.title,
            deadline_at=published.deadline_at,
            submission_format=published.submission_format,
            methodology_file_id=published.methodology_file_id,
            template_file_id=published.template_file_id,
            open_pool_visible=published.open_pool_visible,
            feedback_mode=published.feedback_mode,
        )
        self._uow.versions.add(draft)
        await self._uow.flush()
        for req in await self._uow.requirements.list_by_version(published.id):
            self._uow.requirements.add(
                Requirement(
                    version_id=draft.id,
                    position=req.position,
                    text=req.text,
                    check_hint=req.check_hint,
                    sources=list(req.sources),
                    updated_by=req.updated_by,
                )
            )
        for q in await self._uow.questions.list_by_version(published.id):
            self._uow.questions.add(
                Question(
                    version_id=draft.id,
                    kind=q.kind,
                    position=q.position,
                    text=q.text,
                    options=list(q.options) if q.options else None,
                    correct_option=q.correct_option,
                    reference_answer=q.reference_answer,
                )
            )
        for s in await self._uow.scenarios.list_by_version(published.id):
            if s.status is ScenarioStatus.APPROVED:
                self._uow.scenarios.add(
                    CheckScenario(
                        version_id=draft.id,
                        title=s.title,
                        conditions=s.conditions,
                        steps=list(s.steps),
                        expected=s.expected,
                        evidence_ids=list(s.evidence_ids),
                        status=s.status,
                        source_chat_id=s.source_chat_id,
                    )
                )
        assignment.draft_version_id = draft.id
        await self._uow.commit()
        logger.info("assignment_edit_draft_opened", assignment_id=str(assignment_id), version=draft.number)

    # --- requirements ----------------------------------------------------------------------------

    async def add_requirement(
        self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, data: RequirementInput
    ) -> Requirement:
        _, version = await load_draft(self._uow, teacher_id, assignment_id)
        existing = await self._uow.requirements.list_by_version(version.id)
        requirement = Requirement(
            version_id=version.id,
            position=max((r.position for r in existing), default=0) + 1,
            text=_text(data.text, "text"),
            check_hint=_optional(data.check_hint),
            sources=[dict(MANUAL_SOURCE)],
            updated_by=UpdatedBy.TEACHER,
        )
        self._uow.requirements.add(requirement)
        await self._uow.commit()
        return requirement

    async def update_requirement(
        self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, requirement_id: uuid.UUID, data: PatchRequirementInput
    ) -> Requirement:
        _, version = await load_draft(self._uow, teacher_id, assignment_id)
        requirement = await self._requirement(version, requirement_id)
        if "text" in data.provided and data.text is not None:
            requirement.text = _text(data.text, "text")
        if "check_hint" in data.provided:
            requirement.check_hint = _optional(data.check_hint)
        self._mark_manual(requirement)
        await self._uow.commit()
        return requirement

    async def delete_requirement(
        self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, requirement_id: uuid.UUID
    ) -> None:
        _, version = await load_draft(self._uow, teacher_id, assignment_id)
        requirement = await self._requirement(version, requirement_id)
        await self._uow.requirements.delete(requirement)
        await self._uow.flush()
        renumber_requirements(await self._uow.requirements.list_by_version(version.id))
        await self._uow.commit()

    async def reorder_requirements(
        self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, ids: Sequence[uuid.UUID]
    ) -> list[Requirement]:
        _, version = await load_draft(self._uow, teacher_id, assignment_id)
        items = {r.id: r for r in await self._uow.requirements.list_by_version(version.id)}
        if len(ids) != len(items) or set(ids) != set(items):
            raise ValidationError(
                "requirement.order.mismatch", "Нужно передать все требования черновика", {"ids": "mismatch"}
            )
        for position, rid in enumerate(ids, start=1):
            items[rid].position = position
        await self._uow.commit()
        return sorted(items.values(), key=lambda r: r.position)

    # --- questions -------------------------------------------------------------------------------

    async def add_question(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, data: QuestionInput) -> Question:
        _, version = await load_draft(self._uow, teacher_id, assignment_id)
        rules.validate_question(data.kind, data.text, data.options, data.correct_option)
        existing = await self._uow.questions.list_by_version(version.id)
        question = Question(
            version_id=version.id,
            kind=data.kind,
            position=next_question_position(existing, data.kind),
            text=data.text.strip(),
            options=_clean_options(data.options),
            correct_option=data.correct_option,
            reference_answer=_optional(data.reference_answer),
        )
        self._uow.questions.add(question)
        await self._uow.commit()
        return question

    async def update_question(
        self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, question_id: uuid.UUID, data: PatchQuestionInput
    ) -> Question:
        _, version = await load_draft(self._uow, teacher_id, assignment_id)
        question = await self._uow.questions.get(question_id)
        if question is None or question.version_id != version.id:
            raise NotFoundError("question.not_found", "Вопрос не найден")
        text = data.text.strip() if "text" in data.provided and data.text is not None else question.text
        options = _clean_options(data.options) if "options" in data.provided else question.options
        correct = data.correct_option if "correct_option" in data.provided else question.correct_option
        rules.validate_question(question.kind, text, options, correct)
        question.text, question.options, question.correct_option = text, options, correct
        if "reference_answer" in data.provided:
            question.reference_answer = _optional(data.reference_answer)
        await self._uow.commit()
        return question

    async def delete_question(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, question_id: uuid.UUID) -> None:
        _, version = await load_draft(self._uow, teacher_id, assignment_id)
        question = await self._uow.questions.get(question_id)
        if question is None or question.version_id != version.id:
            raise NotFoundError("question.not_found", "Вопрос не найден")
        await self._uow.questions.delete(question)
        await self._uow.flush()
        renumber_questions(await self._uow.questions.list_by_version(version.id))
        await self._uow.commit()

    # --- publication -----------------------------------------------------------------------------

    async def publish(self, teacher_id: uuid.UUID, assignment_id: uuid.UUID) -> PublishResultDTO:
        assignment, version = await load_draft(self._uow, teacher_id, assignment_id)
        now = self._clock.now()
        requirements = await self._uow.requirements.list_by_version(version.id)
        questions = await self._uow.questions.list_by_version(version.id)
        rules.ensure_publishable(version, requirements, questions, now)
        if assignment.published_version_id is not None:
            previous = await self._uow.versions.get(assignment.published_version_id)
            if previous is not None:
                previous.status = VersionStatus.SUPERSEDED
        version.status = VersionStatus.PUBLISHED
        version.published_at = now
        assignment.published_version_id = version.id
        assignment.draft_version_id = None
        await self._uow.commit()
        await self._tasks.enqueue(SYNC_MEMORY_RULES, version_id=str(version.id))
        logger.info("assignment_published", assignment_id=str(assignment_id), version=version.number)
        return PublishResultDTO(
            assignment_id=assignment.id, version_id=version.id, version_number=version.number, published_at=now
        )

    async def approve_scenario(
        self, teacher_id: uuid.UUID, assignment_id: uuid.UUID, scenario_id: uuid.UUID
    ) -> CheckScenario:
        assignment = await load_assignment(self._uow, teacher_id, assignment_id)
        scenario = await self._uow.scenarios.get(scenario_id)
        version = await self._uow.versions.get(scenario.version_id) if scenario else None
        if scenario is None or version is None or version.assignment_id != assignment.id:
            raise NotFoundError("scenario.not_found", "Сценарий не найден")
        scenario.status = ScenarioStatus.APPROVED
        await self._uow.commit()
        return scenario

    # --- helpers ---------------------------------------------------------------------------------

    def _deadline(self, deadline_date: date) -> datetime:
        deadline_at = rules.deadline_from_date(deadline_date, self._settings.app_timezone)
        if deadline_at <= self._clock.now():
            raise ValidationError(
                "assignment.deadline.past", "Дедлайн должен быть в будущем", {"deadline_date": "past"}
            )
        return deadline_at

    async def _ensure_teaching_load(self, teacher_id: uuid.UUID, discipline_id: uuid.UUID, group_id: uuid.UUID) -> None:
        if not await self._uow.teaching_loads.exists(teacher_id, discipline_id, group_id):
            raise ValidationError(
                "assignment.teaching_load.not_found",
                "Вы не ведёте эту дисциплину в этой группе",
                {"group_id": "not_in_teaching_load"},
            )

    async def _ensure_methodology(self, teacher_id: uuid.UUID, file_id: uuid.UUID | None) -> None:
        if file_id is None:
            return
        stored = await self._uow.files.get(file_id)
        if stored is None or stored.kind is not FileKind.METHODOLOGY or stored.uploaded_by != teacher_id:
            raise ValidationError("file.not_found", "Методичка не найдена", {"methodology_file_id": "not_found"})

    async def _ensure_template(self, teacher_id: uuid.UUID, file_id: uuid.UUID | None) -> None:
        if file_id is None:
            return
        stored = await self._uow.files.get(file_id)
        if stored is None or stored.kind is not FileKind.TEMPLATE or stored.uploaded_by != teacher_id:
            raise ValidationError("file.not_found", "Стартовый код не найден", {"template_file_id": "not_found"})

    async def _check_locks(self, assignment: Assignment, changed: set[LockableField]) -> None:
        if not changed or not assignment.is_published:
            return
        has_submissions = await self._uow.submissions.exists_for_assignment(assignment.id)
        rules.ensure_not_locked(changed, has_submissions)

    async def _requirement(self, version: AssignmentVersion, requirement_id: uuid.UUID) -> Requirement:
        requirement = await self._uow.requirements.get(requirement_id)
        if requirement is None or requirement.version_id != version.id:
            raise NotFoundError("requirement.not_found", "Требование не найдено")
        return requirement

    def _mark_manual(self, requirement: Requirement) -> None:
        requirement.updated_by = UpdatedBy.TEACHER
        requirement.updated_at = self._clock.now()
        requirement.sources = rules.without_stale_profile_note(requirement.sources)
        if not has_source(requirement.sources, RequirementSourceKind.MANUAL.value):
            requirement.sources = [*requirement.sources, dict(MANUAL_SOURCE)]

    async def _sync_requirements(self, version: AssignmentVersion, items: Sequence[RequirementInput]) -> None:
        existing = {r.id: r for r in await self._uow.requirements.list_by_version(version.id)}
        keep: set[uuid.UUID] = set()
        for position, item in enumerate(items, start=1):
            text, hint = _text(item.text, f"requirements.{position - 1}.text"), _optional(item.check_hint)
            current = existing.get(item.id) if item.id else None
            if current is None:
                self._uow.requirements.add(
                    Requirement(
                        version_id=version.id,
                        position=position,
                        text=text,
                        check_hint=hint,
                        sources=[dict(MANUAL_SOURCE)],
                        updated_by=UpdatedBy.TEACHER,
                    )
                )
                continue
            keep.add(current.id)
            current.position = position
            if (current.text, current.check_hint) != (text, hint):
                current.text, current.check_hint = text, hint
                self._mark_manual(current)
        for rid, requirement in existing.items():
            if rid not in keep:
                await self._uow.requirements.delete(requirement)

    async def _sync_questions(self, version: AssignmentVersion, items: Sequence[QuestionInput]) -> None:
        existing = {q.id: q for q in await self._uow.questions.list_by_version(version.id)}
        keep: set[uuid.UUID] = set()
        positions: dict[str, int] = {}
        for item in items:
            rules.validate_question(item.kind, item.text, item.options, item.correct_option)
            positions[item.kind.value] = positions.get(item.kind.value, 0) + 1
            current = existing.get(item.id) if item.id else None
            if current is None or current.kind is not item.kind:
                self._uow.questions.add(
                    Question(
                        version_id=version.id,
                        kind=item.kind,
                        position=positions[item.kind.value],
                        text=item.text.strip(),
                        options=_clean_options(item.options),
                        correct_option=item.correct_option,
                        reference_answer=_optional(item.reference_answer),
                    )
                )
                continue
            keep.add(current.id)
            current.position = positions[item.kind.value]
            current.text = item.text.strip()
            current.options = _clean_options(item.options)
            current.correct_option = item.correct_option
            current.reference_answer = _optional(item.reference_answer)
        for qid, question in existing.items():
            if qid not in keep:
                await self._uow.questions.delete(question)


def _text(value: str, field: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError("requirement.text.empty", "Формулировка пуста", {field: "required"})
    return cleaned


def _optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _clean_options(options: Sequence[str] | None) -> list[str] | None:
    if options is None:
        return None
    cleaned = [o.strip() for o in options if o.strip()]
    return cleaned or None
