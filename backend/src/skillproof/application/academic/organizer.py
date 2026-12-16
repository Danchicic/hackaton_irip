"""``skillproof organizer``: the organiser stand (organizer-kit/seed.yaml), safe to run on every start.

What it does, idempotently:
- imports the academic structure and accounts; a NEW account gets the role password from the environment,
  an existing account keeps its password;
- creates the published assignments of the kit (methodology, starter template, requirements with sources);
  an existing assignment is not changed, except that a deadline closer than ``MIN_DEADLINE_LEFT`` is moved
  forward so the kit stays usable on the day of the check;
- submits the kit's synthetic works through the normal submission scenario (upload → attempt → pipeline in
  the sandbox → review), once per student and assignment.

It never writes results of user actions in advance: no rules, chats, scenarios, analyses, questions, grades or
teacher profile.
"""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import structlog

from skillproof.application.academic.seed import SeedData, SeedImporter, SeedUser
from skillproof.application.dto.files import UploadedFileDTO
from skillproof.application.dto.submissions import SubmitInput
from skillproof.application.files.service import FileService
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.security import AccessClaims
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.submissions.service import SubmissionService
from skillproof.config import Settings
from skillproof.domain.assignments import rules
from skillproof.domain.assignments.entities import (
    Assignment,
    AssignmentVersion,
    FeedbackMode,
    Requirement,
    SubmissionFormat,
    UpdatedBy,
    VersionStatus,
)
from skillproof.domain.common.errors import NotFoundError, ValidationError
from skillproof.domain.common.files import FileKind
from skillproof.domain.identity.entities import Role, User

logger = structlog.get_logger()

DEADLINE_DAYS = 60
MIN_DEADLINE_LEFT = timedelta(days=14)


@dataclass(frozen=True, slots=True)
class KitRequirement:
    text: str
    hint: str | None = None
    ref: str | None = None


@dataclass(frozen=True, slots=True)
class KitSubmission:
    student: str
    file: str


@dataclass(frozen=True, slots=True)
class KitAssignment:
    title: str
    teacher: str
    discipline: str
    group: str
    format: SubmissionFormat
    feedback: FeedbackMode
    requirements: list[KitRequirement]
    methodology: str | None = None
    template: str | None = None
    submissions: list[KitSubmission] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class OrganizerKit:
    structure: SeedData
    assignments: list[KitAssignment]
    root: Path


@dataclass(slots=True)
class OrganizerReport:
    created_users: int = 0
    assignments_created: list[str] = field(default_factory=list)
    assignments_kept: list[str] = field(default_factory=list)
    deadlines_extended: list[str] = field(default_factory=list)
    submissions_created: list[str] = field(default_factory=list)
    submissions_kept: int = 0


def parse_assignments(raw: list[dict[str, Any]]) -> list[KitAssignment]:
    return [
        KitAssignment(
            title=str(a["title"]),
            teacher=str(a["teacher"]),
            discipline=str(a["discipline"]),
            group=str(a["group"]),
            format=SubmissionFormat(str(a["format"])),
            feedback=FeedbackMode(str(a.get("feedback", "manual"))),
            requirements=[
                KitRequirement(text=str(r["text"]), hint=r.get("hint"), ref=r.get("ref"))
                for r in a.get("requirements") or []
            ],
            methodology=a.get("methodology"),
            template=a.get("template"),
            submissions=[
                KitSubmission(student=str(s["student"]), file=str(s["file"])) for s in a.get("submissions") or []
            ],
        )
        for a in raw
    ]


class OrganizerSeeder:
    def __init__(
        self,
        uow: UnitOfWork,
        importer: SeedImporter,
        files: FileService,
        submissions: SubmissionService,
        clock: Clock,
        settings: Settings,
    ) -> None:
        self._uow = uow
        self._importer = importer
        self._files = files
        self._submissions = submissions
        self._clock = clock
        self._settings = settings

    async def run(self, kit: OrganizerKit, passwords: dict[Role, str]) -> OrganizerReport:
        report = OrganizerReport()
        users = []
        for user in kit.structure.users:
            existing = await self._uow.users.get_by_login(user.login)
            password = None if existing is not None else passwords.get(user.role)
            if existing is None and not password:
                raise ValidationError("organizer.password.missing", f"Нет пароля для роли {user.role.value}")
            users.append(
                SeedUser(
                    login=user.login,
                    full_name=user.full_name,
                    short_name=user.short_name,
                    role=user.role,
                    password=password,
                    group=user.group,
                )
            )
        structure = SeedData(
            institutes=kit.structure.institutes,
            disciplines=kit.structure.disciplines,
            semesters=kit.structure.semesters,
            users=users,
            teaching_load=kit.structure.teaching_load,
            memory_rules=[],
        )
        imported = await self._importer.import_seed(structure, sync_memory=False)
        report.created_users = imported.created_users

        for spec in kit.assignments:
            assignment = await self._ensure_assignment(spec, kit.root, report)
            for work in spec.submissions:
                await self._ensure_submission(assignment, work, kit.root, report)
        return report

    async def _ensure_assignment(self, spec: KitAssignment, root: Path, report: OrganizerReport) -> Assignment:
        teacher = await self._user(spec.teacher)
        existing = await self._uow.assignments.find_with_title(teacher.id, spec.title)
        now = self._clock.now()
        if existing is not None:
            report.assignments_kept.append(spec.title)
            version = (
                await self._uow.versions.get(existing.published_version_id) if existing.published_version_id else None
            )
            if version is not None and version.deadline_at - now < MIN_DEADLINE_LEFT:
                version.deadline_at = self._deadline()
                await self._uow.commit()
                report.deadlines_extended.append(spec.title)
            return existing

        claims = AccessClaims(user_id=teacher.id, role=Role.TEACHER)
        methodology = await self._upload(claims, FileKind.METHODOLOGY, root, spec.methodology)
        template = await self._upload(claims, FileKind.TEMPLATE, root, spec.template)
        group = await self._uow.groups.get_by_name(spec.group)
        discipline = await self._uow.disciplines.get_by_name(spec.discipline)
        semester = await self._uow.semesters.get_current()
        if group is None or discipline is None or semester is None:
            raise NotFoundError("organizer.structure.missing", f"Нет группы, дисциплины или семестра для {spec.title}")
        assignment = Assignment(
            teacher_id=teacher.id, discipline_id=discipline.id, group_id=group.id, semester_id=semester.id
        )
        self._uow.assignments.add(assignment)
        await self._uow.flush()
        version = AssignmentVersion(
            assignment_id=assignment.id,
            number=1,
            title=spec.title,
            deadline_at=self._deadline(),
            submission_format=spec.format,
            status=VersionStatus.PUBLISHED,
            methodology_file_id=methodology.id if methodology else None,
            template_file_id=template.id if template else None,
            feedback_mode=spec.feedback,
            published_at=now,
        )
        self._uow.versions.add(version)
        await self._uow.flush()
        assignment.published_version_id = version.id
        for position, item in enumerate(spec.requirements, start=1):
            source: dict[str, str | None]
            if methodology is not None and item.ref:
                source = {"kind": "methodology", "label": methodology.original_name, "ref": item.ref}
            else:
                source = {"kind": "manual", "label": None, "ref": None}
            self._uow.requirements.add(
                Requirement(
                    version_id=version.id,
                    position=position,
                    text=item.text,
                    check_hint=item.hint,
                    sources=[source],
                    updated_by=UpdatedBy.TEACHER,
                )
            )
        await self._uow.commit()
        report.assignments_created.append(spec.title)
        logger.info("organizer_assignment_created", assignment_id=str(assignment.id), format=spec.format.value)
        return assignment

    async def _ensure_submission(
        self, assignment: Assignment, work: KitSubmission, root: Path, report: OrganizerReport
    ) -> None:
        student = await self._user(work.student)
        if await self._uow.submissions.get_by_student(assignment.id, student.id) is not None:
            report.submissions_kept += 1
            return
        version = (
            await self._uow.versions.get(assignment.published_version_id) if assignment.published_version_id else None
        )
        is_archive = version is not None and version.submission_format is SubmissionFormat.ARCHIVE
        claims = AccessClaims(user_id=student.id, role=Role.STUDENT)
        kind = FileKind.PROJECT_ARCHIVE if is_archive else FileKind.SUBMISSION
        uploaded = await self._upload(claims, kind, root, work.file)
        assert uploaded is not None
        await self._submissions.submit(
            student.id, assignment.id, SubmitInput(repo_url=None, file_id=uploaded.id, comment=None)
        )
        report.submissions_created.append(f"{work.student}: {Path(work.file).name}")

    async def _upload(
        self, claims: AccessClaims, kind: FileKind, root: Path, relative: str | None
    ) -> UploadedFileDTO | None:
        if relative is None:
            return None
        data = await asyncio.to_thread(_read_kit_file, root, relative)
        return await self._files.upload(claims, kind, Path(relative).name, "application/octet-stream", data)

    async def _user(self, login: str) -> User:
        user = await self._uow.users.get_by_login(login)
        if user is None:
            raise NotFoundError("organizer.user.missing", f"Нет пользователя {login}")
        return user

    def _deadline(self) -> datetime:
        today = self._clock.now().date()
        return rules.deadline_from_date(today + timedelta(days=DEADLINE_DAYS), self._settings.app_timezone)


def _read_kit_file(root: Path, relative: str) -> bytes:
    path = (root / relative).resolve()
    if root.resolve() not in path.parents or not path.is_file():
        raise NotFoundError("organizer.file.missing", f"Нет файла набора: {relative}")
    return path.read_bytes()


def new_kit(structure: SeedData, raw_assignments: list[dict[str, Any]], root: Path) -> OrganizerKit:
    return OrganizerKit(structure=structure, assignments=parse_assignments(raw_assignments), root=root)
