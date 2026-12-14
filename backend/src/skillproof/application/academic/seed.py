"""Idempotent import of the academic structure and users (section 9)."""

import secrets
import string
from dataclasses import dataclass, field
from datetime import date

import structlog

from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.security import PasswordHasher
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.domain.academic.entities import Course, Discipline, Group, Institute, Semester, TeachingLoad
from skillproof.domain.common.errors import NotFoundError, ValidationError
from skillproof.domain.identity.entities import Role, User

logger = structlog.get_logger()


@dataclass(frozen=True, slots=True)
class SeedCourse:
    number: int
    groups: list[str]


@dataclass(frozen=True, slots=True)
class SeedInstitute:
    code: str
    name: str
    courses: list[SeedCourse]


@dataclass(frozen=True, slots=True)
class SeedSemester:
    name: str
    starts_on: date
    ends_on: date
    current: bool = False


@dataclass(frozen=True, slots=True)
class SeedUser:
    login: str
    full_name: str
    short_name: str
    role: Role
    password: str | None = None
    group: str | None = None


@dataclass(frozen=True, slots=True)
class SeedLoad:
    teacher: str
    discipline: str
    groups: list[str]
    semester: str | None = None


@dataclass(frozen=True, slots=True)
class SeedMemoryRule:
    teacher: str
    discipline: str
    text: str


@dataclass(frozen=True, slots=True)
class SeedData:
    institutes: list[SeedInstitute] = field(default_factory=list)
    disciplines: list[str] = field(default_factory=list)
    semesters: list[SeedSemester] = field(default_factory=list)
    users: list[SeedUser] = field(default_factory=list)
    teaching_load: list[SeedLoad] = field(default_factory=list)
    memory_rules: list[SeedMemoryRule] = field(default_factory=list)


@dataclass(slots=True)
class SeedReport:
    created_users: int = 0
    updated_users: int = 0
    generated_passwords: dict[str, str] = field(default_factory=dict)
    memory_rules: int = 0
    memory_errors: int = 0


def generate_password(length: int = 12) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


class SeedImporter:
    def __init__(self, uow: UnitOfWork, hasher: PasswordHasher, agents: AgentClient) -> None:
        self._uow = uow
        self._hasher = hasher
        self._agents = agents

    async def import_seed(self, data: SeedData, *, sync_memory: bool = True) -> SeedReport:
        report = SeedReport()
        groups: dict[str, Group] = {}
        for item in data.institutes:
            institute = await self._uow.institutes.get_by_code(item.code)
            if institute is None:
                institute = Institute(code=item.code, name=item.name)
                self._uow.institutes.add(institute)
                await self._uow.flush()
            institute.name = item.name
            for course_data in item.courses:
                course = await self._uow.courses.get_by_number(institute.id, course_data.number)
                if course is None:
                    course = Course(institute_id=institute.id, number=course_data.number)
                    self._uow.courses.add(course)
                    await self._uow.flush()
                for name in course_data.groups:
                    group = await self._uow.groups.get_by_name(name)
                    if group is None:
                        group = Group(course_id=course.id, name=name)
                        self._uow.groups.add(group)
                    group.course_id = course.id
                    groups[name] = group
        await self._uow.flush()

        disciplines: dict[str, Discipline] = {}
        for name in data.disciplines:
            discipline = await self._uow.disciplines.get_by_name(name)
            if discipline is None:
                discipline = Discipline(name=name)
                self._uow.disciplines.add(discipline)
            disciplines[name] = discipline

        semesters: dict[str, Semester] = {}
        if any(s.current for s in data.semesters):
            await self._uow.semesters.clear_current()
        for s in data.semesters:
            semester = await self._uow.semesters.get_by_name(s.name)
            if semester is None:
                semester = Semester(name=s.name, starts_on=s.starts_on, ends_on=s.ends_on)
                self._uow.semesters.add(semester)
            semester.starts_on, semester.ends_on, semester.is_current = s.starts_on, s.ends_on, s.current
            semesters[s.name] = semester
        await self._uow.flush()

        users: dict[str, User] = {}
        for u in data.users:
            group = None
            if u.role is Role.STUDENT:
                group = groups.get(u.group or "") or (await self._uow.groups.get_by_name(u.group or ""))
                if group is None:
                    raise ValidationError("seed.group.unknown", f"Неизвестная группа у {u.login}: {u.group}")
            user = await self._uow.users.get_by_login(u.login)
            password = u.password
            if user is None:
                if password is None:
                    password = generate_password()
                    report.generated_passwords[u.login] = password
                user = User(
                    login=u.login,
                    password_hash=self._hasher.hash(password),
                    full_name=u.full_name,
                    short_name=u.short_name,
                    role=u.role,
                )
                self._uow.users.add(user)
                report.created_users += 1
            else:
                report.updated_users += 1
                if password is not None and not self._hasher.verify(user.password_hash, password):
                    user.password_hash = self._hasher.hash(password)
            user.full_name, user.short_name, user.role = u.full_name, u.short_name, u.role
            user.group_id = group.id if group else None
            user.is_active = True
            users[u.login] = user
        await self._uow.flush()

        current = next((s for s in semesters.values() if s.is_current), None) or await self._uow.semesters.get_current()
        for load in data.teaching_load:
            teacher = users.get(load.teacher) or await self._uow.users.get_by_login(load.teacher)
            discipline = disciplines.get(load.discipline) or await self._uow.disciplines.get_by_name(load.discipline)
            semester = semesters.get(load.semester or "") or current
            if teacher is None or discipline is None or semester is None:
                raise ValidationError("seed.teaching_load.invalid", f"Нагрузка {load.teacher}/{load.discipline}")
            for group_name in load.groups:
                group = groups.get(group_name) or await self._uow.groups.get_by_name(group_name)
                if group is None:
                    raise ValidationError("seed.group.unknown", f"Неизвестная группа {group_name}")
                if await self._uow.teaching_loads.find(teacher.id, discipline.id, group.id, semester.id) is None:
                    self._uow.teaching_loads.add(
                        TeachingLoad(
                            teacher_id=teacher.id,
                            discipline_id=discipline.id,
                            group_id=group.id,
                            semester_id=semester.id,
                        )
                    )
        await self._uow.commit()
        logger.info("seed_imported", created_users=report.created_users, updated_users=report.updated_users)

        if sync_memory:
            for rule in data.memory_rules:
                teacher = users.get(rule.teacher)
                discipline = disciplines.get(rule.discipline)
                if teacher is None or discipline is None:
                    continue
                try:
                    await self._agents.create_memory_rule(
                        teacher.id, discipline.id, rule.text, f"seed:{rule.teacher}:{rule.discipline}:{rule.text}"
                    )
                    report.memory_rules += 1
                except Exception as exc:  # noqa: BLE001 - the agent service may be down during import
                    report.memory_errors += 1
                    logger.warning("memory_rule_import_failed", error_type=type(exc).__name__)
        return report


class UserAdminService:
    def __init__(self, uow: UnitOfWork, hasher: PasswordHasher) -> None:
        self._uow = uow
        self._hasher = hasher

    async def set_password(self, login: str, password: str) -> None:
        user = await self._uow.users.get_by_login(login)
        if user is None:
            raise NotFoundError("user.not_found", f"Нет пользователя {login}")
        user.password_hash = self._hasher.hash(password)
        await self._uow.commit()
        logger.info("password_reset", user_id=str(user.id))

    async def deactivate(self, login: str) -> None:
        user = await self._uow.users.get_by_login(login)
        if user is None:
            raise NotFoundError("user.not_found", f"Нет пользователя {login}")
        user.is_active = False
        await self._uow.commit()
        logger.info("user_deactivated", user_id=str(user.id))
