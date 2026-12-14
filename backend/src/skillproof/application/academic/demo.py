"""``skillproof demo``: published assignments, submissions, check results and grades from the mockup.

Runs after ``skillproof import``. Idempotent: an assignment that already exists (same teacher and title) is skipped.
All data is synthetic. Dates are taken from the mockup (December 2026) and shifted forward when they are past.
"""

import hashlib
import random
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import structlog

from skillproof.application.academic.demo_files import make_pdf, make_repo_zip
from skillproof.application.dto.agents import SubmissionChatInput
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.config import AgentClientKind, Settings
from skillproof.domain.academic.entities import Discipline, Group, Semester
from skillproof.domain.assignments import rules
from skillproof.domain.assignments.entities import (
    Assignment,
    AssignmentVersion,
    FeedbackMode,
    Question,
    QuestionKind,
    Requirement,
    SubmissionFormat,
    UpdatedBy,
    VersionStatus,
)
from skillproof.domain.common.errors import NotFoundError
from skillproof.domain.common.files import FileKind, StoredFile
from skillproof.domain.identity.entities import Role, User
from skillproof.domain.reviews.entities import (
    AgentChat,
    ChatKind,
    Grade,
    IndividualQuestion,
    RequirementResult,
    RequirementResultStatus,
    ReviewRun,
    RunStatus,
    SimilarityResult,
    StudentFeedbackItem,
)
from skillproof.domain.submissions.entities import (
    STAGE_ORDER,
    AttemptStatus,
    PipelineRun,
    PipelineRunStatus,
    PipelineStage,
    Sandbox,
    SandboxProviderKind,
    SandboxStatus,
    StageStatus,
    Submission,
    SubmissionAttempt,
)

logger = structlog.get_logger()

MOCKUP_TODAY = date(2026, 12, 12)
PDF = "application/pdf"

# --- content from the mockup screens ------------------------------------------------------------

LAB3_REQUIREMENTS = [
    ("В репозитории есть README с инструкцией запуска", "Проверить README.md"),
    ("Реализованы CRUD-эндпоинты для сущности «Заметка»", "Вызвать POST/GET/PUT/DELETE /notes"),
    ("Данные хранятся в PostgreSQL, миграции оформлены", "Проверить миграции и подключение к БД"),
    ("Покрытие тестами не ниже 70 %", "Запустить pytest --cov"),
    ("Проект запускается командой docker compose up", "Поднять проект на ВМ"),
    ("В README описаны архитектура и принятые решения", "Проверить раздел об архитектуре"),
]
LAB3_OPEN = [
    ("Почему для обновления заметки выбран PUT, а не PATCH?", "Клиент отправляет заметку целиком; PUT идемпотентен."),
    (
        "Как устроены миграции и что произойдёт при откате последней?",
        "Миграции версионируются, откат удаляет изменения.",
    ),
    ("Какие сценарии покрыты тестами, а какие — нет и почему?", "Перечислить покрытые и непокрытые сценарии."),
    ("Что изменится в архитектуре, если добавить авторизацию?", "Появится слой аутентификации и проверка прав."),
]
LAB3_CLOSED = [
    ("Какой код ответа вернёт успешное создание заметки?", ["200", "201", "204", "302"], 1),
    ("Какой метод HTTP идемпотентен?", ["POST", "PUT", "CONNECT"], 1),
    ("Что хранит том в docker compose в этой работе?", ["Код приложения", "Данные PostgreSQL", "Логи тестов"], 1),
]
LAB3_INDIVIDUAL = [
    (
        "Почему в services/notes.py обновление заметки не покрыто ни одним тестом "
        "и какие проверки вы бы добавили первыми?",
        "Покрытие 58 % при пороге 70 %",
    ),
    (
        "Вы ответили, что идемпотентен POST. Чем тогда отличается повторный POST от повторного PUT в вашем сервисе?",
        "Неверный ответ на закрытый вопрос",
    ),
    (
        "Что вернёт ваш API, если запросить заметку с несуществующим идентификатором, и где это обрабатывается в коде?",
        "Обработка ошибок в routes/notes.py",
    ),
]
LAB3_ROWS: dict[str, tuple[int, int, int, int | None]] = {
    # full name: (December day, similarity %, requirements passed, grade)
    "Алексеев Дмитрий": (9, 12, 5, None),
    "Борисова Мария": (8, 4, 6, 5),
    "Власов Игорь": (10, 61, 4, None),
    "Гусева Елена": (7, 9, 6, 3),
    "Денисов Артём": (10, 15, 6, 4),
    "Зайцев Кирилл": (11, 7, 5, None),
    "Иванова Дарья": (9, 6, 6, 5),
    "Козлов Никита": (11, 18, 5, None),
    "Лебедева Анна": (8, 3, 6, 4),
    "Морозов Павел": (10, 21, 5, None),
    "Орлов Тимур": (7, 8, 6, 5),
    "Павлова Вера": (11, 10, 5, None),
    "Семёнова Алиса": (10, 5, 6, None),
    "Тарасов Марк": (11, 14, 5, None),
    "Устинова Ева": (9, 11, 6, None),
    "Филиппов Денис": (11, 9, 5, None),
    "Хохлова Ника": (10, 6, 6, None),
}
LAB3_FAILED_UP_LOG = (
    "$ docker compose up -d\nContainer notes-db   Healthy\nContainer notes-api  Starting\n"
    'notes-api  | File "/app/config.py", line 7, in <module>\n'
    'notes-api  |     DATABASE_URL = os.environ["DATABASE_URL"]'
)
LAB3_FAILED_UP_ERROR = "notes-api  | KeyError: 'DATABASE_URL'\nContainer notes-api exited with code 1"
STAGE_LOGS = {
    "clone": (
        "$ git clone https://github.com/{repo}\nCloning into 'notes-api'...\nHEAD is now at {sha} add endpoint",
        4,
    ),
    "build": ("$ docker compose build\n[+] Building 71.8s (12/12) FINISHED", 72),
    "up": ("$ docker compose up -d\nContainer notes-db   Healthy\nContainer notes-api  Started", 18),
}


@dataclass(frozen=True, slots=True)
class WorkSpec:
    teacher: str
    discipline: str
    group: str
    title: str
    created: date
    deadline: date
    fmt: SubmissionFormat
    requirements: list[tuple[str, str | None]]
    open_questions: list[tuple[str, str]] = field(default_factory=list)
    closed_questions: list[tuple[str, list[str], int]] = field(default_factory=list)
    methodology: tuple[str, int] | None = None
    open_pool_visible: bool = True


@dataclass(slots=True)
class DemoReport:
    assignments: int = 0
    submissions: int = 0
    skipped: list[str] = field(default_factory=list)


@dataclass(slots=True)
class _Ctx:
    assignment: Assignment
    version: AssignmentVersion
    requirements: list[Requirement]
    teacher: User


class DemoBuilder:
    def __init__(
        self, uow: UnitOfWork, storage: FileStorage, agents: AgentClient, clock: Clock, settings: Settings
    ) -> None:
        self._uow = uow
        self._storage = storage
        self._agents = agents
        self._clock = clock
        self._settings = settings
        self._tz = ZoneInfo(settings.app_timezone)
        today = clock.now().astimezone(self._tz).date()
        # Lab 3 must still be open (deadline 18 Dec): shift the whole timeline when the mockup date is past.
        self._shift = timedelta(days=(today - MOCKUP_TODAY).days) if today > date(2026, 12, 17) else timedelta()
        self._rnd = random.Random(20261212)
        self._users: dict[str, User] = {}

    # --- helpers ---------------------------------------------------------------------------------

    def _date(self, value: date) -> date:
        return value + self._shift

    def _at(self, day: date, hour: int = 12, minute: int = 0) -> datetime:
        return datetime.combine(self._date(day), time(hour, minute), tzinfo=self._tz).astimezone(UTC)

    async def _user(self, login: str) -> User:
        if login not in self._users:
            user = await self._uow.users.get_by_login(login)
            if user is None:
                raise NotFoundError("demo.user.missing", f"Нет пользователя {login}: сначала выполните import")
            self._users[login] = user
        return self._users[login]

    async def _group(self, name: str) -> Group:
        group = await self._uow.groups.get_by_name(name)
        if group is None:
            raise NotFoundError("demo.group.missing", f"Нет группы {name}: сначала выполните import")
        return group

    async def _discipline(self, name: str) -> Discipline:
        discipline = await self._uow.disciplines.get_by_name(name)
        if discipline is None:
            raise NotFoundError("demo.discipline.missing", f"Нет дисциплины {name}")
        return discipline

    async def _students(self, group: Group) -> list[User]:
        students = [u for u in await self._uow.users.list_by_group(group.id) if u.role is Role.STUDENT and u.is_active]
        return sorted(students, key=lambda u: u.full_name)

    async def _file(
        self, kind: FileKind, bucket: str, name: str, data: bytes, owner: User | None, pages: int | None
    ) -> StoredFile:
        stored = StoredFile(
            bucket=bucket,
            object_key="",
            original_name=name,
            content_type=PDF if name.endswith(".pdf") else "application/zip",
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            kind=kind,
            uploaded_by=owner.id if owner else None,
            page_count=pages,
        )
        stored.object_key = f"{kind.value}/{stored.id}{'.pdf' if name.endswith('.pdf') else '.zip'}"
        await self._storage.put(stored.bucket, stored.object_key, data, stored.content_type)
        self._uow.files.add(stored)
        await self._uow.flush()
        return stored

    # --- assignments -----------------------------------------------------------------------------

    async def _assignment(self, spec: WorkSpec, semester: Semester) -> _Ctx | None:
        teacher = await self._user(spec.teacher)
        if await self._uow.assignments.exists_with_title(teacher.id, spec.title):
            return None
        group = await self._group(spec.group)
        discipline = await self._discipline(spec.discipline)
        created_at = self._at(spec.created, 10, 0)
        assignment = Assignment(
            teacher_id=teacher.id,
            discipline_id=discipline.id,
            group_id=group.id,
            semester_id=semester.id,
            created_at=created_at,
        )
        self._uow.assignments.add(assignment)
        await self._uow.flush()
        methodology = None
        if spec.methodology:
            name, pages = spec.methodology
            methodology = await self._file(
                FileKind.METHODOLOGY,
                self._settings.s3_bucket_methodology,
                name,
                make_pdf(name, pages),
                teacher,
                pages,
            )
        version = AssignmentVersion(
            assignment_id=assignment.id,
            number=1,
            title=spec.title,
            deadline_at=rules.deadline_from_date(self._date(spec.deadline), self._settings.app_timezone),
            submission_format=spec.fmt,
            status=VersionStatus.PUBLISHED,
            methodology_file_id=methodology.id if methodology else None,
            open_pool_visible=spec.open_pool_visible,
            feedback_mode=FeedbackMode.MANUAL,
            published_at=created_at + timedelta(hours=1),
            created_at=created_at,
        )
        self._uow.versions.add(version)
        await self._uow.flush()
        assignment.published_version_id = version.id
        requirements = []
        for position, (text, hint) in enumerate(spec.requirements, start=1):
            sources: list[dict[str, str | None]] = [{"kind": "manual", "label": None, "ref": None}]
            if methodology is not None:
                sources = [{"kind": "methodology", "label": methodology.original_name, "ref": f"p. {position + 1}"}]
            requirement = Requirement(
                version_id=version.id,
                position=position,
                text=text,
                check_hint=hint,
                sources=sources,
                updated_by=UpdatedBy.TEACHER,
            )
            self._uow.requirements.add(requirement)
            requirements.append(requirement)
        for position, (text, answer) in enumerate(spec.open_questions, start=1):
            self._uow.questions.add(
                Question(
                    version_id=version.id,
                    kind=QuestionKind.OPEN,
                    position=position,
                    text=text,
                    reference_answer=answer,
                )
            )
        for position, (text, options, correct) in enumerate(spec.closed_questions, start=1):
            self._uow.questions.add(
                Question(
                    version_id=version.id,
                    kind=QuestionKind.CLOSED,
                    position=position,
                    text=text,
                    options=options,
                    correct_option=correct,
                )
            )
        await self._uow.flush()
        return _Ctx(assignment=assignment, version=version, requirements=requirements, teacher=teacher)

    # --- submissions -----------------------------------------------------------------------------

    async def _attempt(
        self, ctx: _Ctx, student: User, submitted_at: datetime, status: AttemptStatus
    ) -> SubmissionAttempt:
        submission = Submission(assignment_id=ctx.assignment.id, student_id=student.id, created_at=submitted_at)
        self._uow.submissions.add(submission)
        await self._uow.flush()
        attempt = SubmissionAttempt(
            submission_id=submission.id,
            number=1,
            assignment_version_id=ctx.version.id,
            kind=ctx.version.submission_format,
            submitted_at=submitted_at,
            status=status,
            created_at=submitted_at,
        )
        slug = student.login.replace("_", "-")
        if attempt.kind is SubmissionFormat.GITHUB:
            owner = "d-alekseev" if student.login == "student" else f"{slug}-dev"
            attempt.repo_url = f"https://github.com/{owner}/notes-api"
            attempt.commit_sha = hashlib.sha1(f"{owner}{ctx.version.id}".encode(), usedforsecurity=False).hexdigest()
            archive = await self._file(
                FileKind.SUBMISSION_ARCHIVE,
                self._settings.s3_bucket_submissions,
                "notes-api.zip",
                make_repo_zip(owner, self._rnd.randint(1, 9)),
                None,
                None,
            )
            attempt.archive_file_id = archive.id
        else:
            pages = self._rnd.randint(6, 14)
            prefix = "pr2" if "№2" in ctx.version.title else "report"
            surname = slug
            if student.login == "student":
                surname = "alekseev"
            name = f"{prefix}_{surname}.pdf"
            document = await self._file(
                FileKind.SUBMISSION,
                self._settings.s3_bucket_submissions,
                name,
                make_pdf(ctx.version.title.encode("ascii", "ignore").decode() or "report", pages),
                student,
                pages,
            )
            attempt.file_id = document.id
        self._uow.attempts.add(attempt)
        await self._uow.flush()
        submission.current_attempt_id = attempt.id
        if attempt.kind is SubmissionFormat.GITHUB:
            await self._pipeline(attempt, submitted_at, failed=status is AttemptStatus.DEPLOY_FAILED)
        return attempt

    async def _pipeline(self, attempt: SubmissionAttempt, started: datetime, *, failed: bool) -> None:
        run = PipelineRun(
            attempt_id=attempt.id,
            number=1,
            status=PipelineRunStatus.FAILED if failed else PipelineRunStatus.SUCCEEDED,
            started_at=started,
            finished_at=started + timedelta(seconds=94),
        )
        self._uow.pipeline_runs.add(run)
        await self._uow.flush()
        repo = (attempt.repo_url or "").removeprefix("https://github.com/")
        for position, code in enumerate(STAGE_ORDER, start=1):
            log, seconds = STAGE_LOGS[code.value]
            stage = PipelineStage(
                run_id=run.id,
                code=code,
                position=position,
                status=StageStatus.OK,
                duration_ms=seconds * 1000,
                log_tail=log.format(repo=repo, sha=(attempt.commit_sha or "")[:7]),
            )
            if failed and code.value == "up":
                stage.status = StageStatus.FAILED
                stage.log_tail = LAB3_FAILED_UP_LOG
                stage.error_excerpt = LAB3_FAILED_UP_ERROR
            self._uow.pipeline_stages.add(stage)
        if not failed:
            self._uow.sandboxes.add(
                Sandbox(
                    attempt_id=attempt.id,
                    provider=SandboxProviderKind.LOCAL_DOCKER,
                    status=SandboxStatus.STOPPED,
                    external_ref=f"skillproof-sbx-demo-{attempt.id}",
                    workdir=self._settings.sandbox_workdir,
                    expires_at=started + timedelta(hours=4),
                )
            )
        await self._uow.flush()

    async def _review(
        self,
        ctx: _Ctx,
        attempt: SubmissionAttempt,
        passed: int,
        *,
        similarity_percent: int,
        published: bool,
        individual: list[tuple[str, str]] | None = None,
    ) -> None:
        finished = attempt.submitted_at + timedelta(minutes=7)
        failed_positions = self._failed_positions(len(ctx.requirements), passed)
        run = ReviewRun(
            attempt_id=attempt.id,
            number=1,
            idempotency_key=f"demo:review:{attempt.id}",
            status=RunStatus.COMPLETED,
            agent_run_id=f"demo-{attempt.id}",
            requirements_passed=passed,
            requirements_total=len(ctx.requirements),
            teacher_summary=(
                f"Выполнено {passed} из {len(ctx.requirements)} требований. "
                + ("Все требования подтверждены." if passed == len(ctx.requirements) else "Есть невыполненные пункты.")
            ),
            finished_at=finished,
            created_at=attempt.submitted_at + timedelta(minutes=2),
        )
        self._uow.review_runs.add(run)
        await self._uow.flush()
        for requirement in ctx.requirements:
            ok = requirement.position not in failed_positions
            coverage = "покрыт" in requirement.text.lower()
            evidence = [
                {
                    "id": f"ev-{requirement.position}",
                    "kind": "test" if coverage else ("http" if attempt.kind is SubmissionFormat.GITHUB else "page"),
                    "ref": "pytest --cov" if coverage else ("GET /notes" if attempt.repo_url else "p. 3"),
                    "excerpt": "TOTAL coverage 58%" if coverage and not ok else "Проверка пройдена",
                }
            ]
            explanation = "Требование выполнено, подтверждено проверкой."
            if not ok:
                explanation = (
                    "Не пройдено · фактическое покрытие 58 %" if coverage else "Требование выполнено не полностью."
                )
            self._uow.requirement_results.add(
                RequirementResult(
                    review_run_id=run.id,
                    requirement_id=requirement.id,
                    status=RequirementResultStatus.PASSED if ok else RequirementResultStatus.FAILED,
                    explanation=explanation,
                    evidence=evidence,
                )
            )
            if not ok:
                self._uow.feedback.add(
                    StudentFeedbackItem(
                        attempt_id=attempt.id,
                        requirement_id=requirement.id,
                        review_run_id=run.id,
                        text=(
                            "Покрытие тестами ниже требуемого: добавьте тесты на обновление и ошибки валидации."
                            if coverage
                            else "Пункт выполнен не полностью — перечитайте требование и доработайте его."
                        ),
                        visible_to_student=published,
                    )
                )
        questions = individual or [
            (f"Объясните, как в вашей работе выполнено требование «{ctx.requirements[0].text}».", "Отчёт проверки"),
            ("Какое решение в работе далось сложнее всего и почему?", "Сводка проверки"),
        ]
        for text, basis in questions:
            self._uow.individual_questions.add(
                IndividualQuestion(
                    attempt_id=attempt.id,
                    review_run_id=run.id,
                    text=text,
                    basis=basis,
                    reference_answer="Ожидается объяснение со ссылкой на конкретное место в работе.",
                    visible_to_student=published,
                )
            )
        self._uow.similarity.add(
            SimilarityResult(attempt_id=attempt.id, score=similarity_percent / 100, matches=[], excluded_template=True)
        )
        attempt.status = AttemptStatus.REVIEWED
        await self._uow.flush()

    @staticmethod
    def _failed_positions(total: int, passed: int) -> set[int]:
        order = [4, 6, 2, 3, 5, 1]  # coverage fails first, as in the mockup
        candidates = [p for p in order if p <= total] + [p for p in range(1, total + 1) if p not in order]
        return set(candidates[: max(0, total - passed)])

    def _grade(self, ctx: _Ctx, attempt: SubmissionAttempt, value: int) -> None:
        self._uow.grades.add(
            Grade(
                attempt_id=attempt.id,
                value=value,
                graded_by=ctx.teacher.id,
                graded_at=attempt.submitted_at + timedelta(days=2),
                comment="Работа принята." if value >= 4 else "Есть замечания, см. комментарии к требованиям.",
            )
        )

    async def _fill(
        self,
        ctx: _Ctx,
        students: list[User],
        *,
        submit_days: list[date],
        graded: bool,
        reviewed: bool = True,
    ) -> int:
        """Typical submissions for the rest of a group (deterministic)."""
        count = 0
        for index, student in enumerate(students):
            day = submit_days[index % len(submit_days)]
            submitted_at = self._at(day, 12 + index % 9, (index * 7) % 60)
            attempt = await self._attempt(ctx, student, submitted_at, AttemptStatus.REVIEWING)
            count += 1
            if reviewed:
                total = len(ctx.requirements)
                passed = total if self._rnd.random() < 0.6 else total - 1
                await self._review(ctx, attempt, passed, similarity_percent=self._rnd.randint(2, 19), published=graded)
                if graded:
                    self._grade(ctx, attempt, 5 if passed == total else self._rnd.choice([3, 4]))
        return count

    # --- scenario --------------------------------------------------------------------------------

    async def build(self) -> DemoReport:
        report = DemoReport()
        semester = await self._uow.semesters.get_current()
        if semester is None:
            raise NotFoundError("demo.semester.missing", "Нет текущего семестра: сначала выполните import")
        alekseev = await self._user("student")
        alekseev_chat_attempt: SubmissionAttempt | None = None

        # Веб-разработка · ИКБО-01-23 (screens 1, 6, 7, С2–С5) ------------------------------------
        lab3 = await self._assignment(
            WorkSpec(
                "teacher",
                "Веб-разработка",
                "ИКБО-01-23",
                "Лабораторная №3 · REST API сервиса заметок",
                date(2026, 12, 1),
                date(2026, 12, 18),
                SubmissionFormat.GITHUB,
                [(t, h) for t, h in LAB3_REQUIREMENTS],
                LAB3_OPEN,
                LAB3_CLOSED,
                ("lab3_metodichka.pdf", 14),
            ),
            semester,
        )
        if lab3 is None:
            report.skipped.append("Лабораторная №3")
        else:
            report.assignments += 1
            group = await self._group("ИКБО-01-23")
            for student in await self._students(group):
                row = LAB3_ROWS.get(student.full_name)
                if student.login == "student2":
                    await self._attempt(
                        lab3, student, self._at(date(2026, 12, 12), 14, 40), AttemptStatus.DEPLOY_FAILED
                    )
                    report.submissions += 1
                    continue
                if row is None:
                    continue
                day, similarity, passed, grade = row
                hour, minute = (21, 14) if student.login == "student" else (10 + day % 10, (day * 13) % 60)
                attempt = await self._attempt(
                    lab3, student, self._at(date(2026, 12, day), hour, minute), AttemptStatus.REVIEWING
                )
                report.submissions += 1
                await self._review(
                    lab3,
                    attempt,
                    passed,
                    similarity_percent=similarity,
                    published=grade is not None,
                    individual=LAB3_INDIVIDUAL if student.login == "student" else None,
                )
                if grade is not None:
                    self._grade(lab3, attempt, grade)
                if student.login == "student":
                    alekseev_chat_attempt = attempt

        lab2 = await self._assignment(
            WorkSpec(
                "teacher",
                "Веб-разработка",
                "ИКБО-01-23",
                "Лабораторная №2 · Вёрстка и адаптивность",
                date(2026, 11, 10),
                date(2026, 11, 27),
                SubmissionFormat.GITHUB,
                [
                    ("Вёрстка адаптивна для ширины 360, 768 и 1280 px", "Открыть страницу в трёх размерах"),
                    ("Используется семантическая разметка HTML5", None),
                    ("Стили организованы по методологии BEM", None),
                    ("Страница проходит проверку валидатора W3C без ошибок", "Запустить валидатор"),
                ],
                [("Чем flex отличается от grid и где вы использовали каждый?", "Одномерная и двумерная раскладка.")],
                [("Какая единица зависит от размера шрифта корня?", ["px", "em", "rem", "vh"], 2)],
            ),
            semester,
        )
        if lab2 is None:
            report.skipped.append("Лабораторная №2")
        else:
            report.assignments += 1
            students = await self._students(await self._group("ИКБО-01-23"))
            days = [date(2026, 11, d) for d in (20, 22, 24, 25, 26, 27)]
            # Screen С2: Lab 2 of the demo student is still «На проверке».
            others = [s for s in students if s.login != "student"]
            report.submissions += await self._fill(lab2, others[:15], submit_days=days, graded=True)
            rest = [s for s in students if s not in others[:15]]
            report.submissions += await self._fill(lab2, rest, submit_days=days, graded=False)

        lab1 = await self._assignment(
            WorkSpec(
                "teacher",
                "Веб-разработка",
                "ИКБО-01-23",
                "Лабораторная №1 · Git и рабочее окружение",
                date(2026, 10, 12),
                date(2026, 10, 30),
                SubmissionFormat.GITHUB,
                [
                    ("Репозиторий содержит .gitignore для выбранного стека", None),
                    ("История коммитов осмысленная, не менее пяти коммитов", "git log --oneline"),
                    ("Окружение поднимается по инструкции из README", None),
                ],
                [("Зачем нужен .gitignore?", "Чтобы не коммитить артефакты сборки и секреты.")],
            ),
            semester,
        )
        if lab1 is None:
            report.skipped.append("Лабораторная №1")
        else:
            report.assignments += 1
            students = await self._students(await self._group("ИКБО-01-23"))
            days = [date(2026, 10, d) for d in (20, 24, 27, 29, 30)]
            report.submissions += await self._fill(lab1, students, submit_days=days, graded=True)
            existing = await self._uow.grades.get_for_attempt_of(lab1.assignment.id, alekseev.id)
            if existing is not None:
                existing.value = 5

        coursework = await self._assignment(
            WorkSpec(
                "teacher",
                "Базы данных",
                "УЭБО-01-23",
                "Курсовой проект · Этап 1",
                date(2026, 12, 3),
                date(2026, 12, 22),
                SubmissionFormat.FILE,
                [
                    ("Описана предметная область и её основные сущности", None),
                    ("Построена концептуальная модель данных", None),
                    ("Обоснован выбор СУБД", None),
                ],
                [("Какие сущности вы выделили и почему?", "Перечень сущностей с обоснованием.")],
            ),
            semester,
        )
        if coursework is None:
            report.skipped.append("Курсовой проект · Этап 1")
        else:
            report.assignments += 1
            students = await self._students(await self._group("УЭБО-01-23"))
            days = [date(2026, 12, d) for d in (8, 9, 10, 11)]
            report.submissions += await self._fill(coursework, students[:5], submit_days=days, graded=False)

        # Базы данных · ИКБО-01-23 (screens С2а, С3а–С5а) -----------------------------------------
        pr1 = await self._assignment(
            WorkSpec(
                "teacher_db",
                "Базы данных",
                "ИКБО-01-23",
                "Практическая №1 · ER-диаграмма предметной области",
                date(2026, 10, 5),
                date(2026, 10, 26),
                SubmissionFormat.FILE,
                [
                    ("Выделены сущности и их атрибуты", None),
                    ("Указаны связи и их мощность", None),
                    ("Диаграмма оформлена в нотации Чена или «вороньей лапки»", None),
                ],
            ),
            semester,
        )
        if pr1 is None:
            report.skipped.append("Практическая №1")
        else:
            report.assignments += 1
            students = await self._students(await self._group("ИКБО-01-23"))
            report.submissions += await self._fill(
                pr1, students, submit_days=[date(2026, 10, d) for d in (19, 22, 25)], graded=True
            )
            existing = await self._uow.grades.get_for_attempt_of(pr1.assignment.id, alekseev.id)
            if existing is not None:
                existing.value = 4

        pr2 = await self._assignment(
            WorkSpec(
                "teacher_db",
                "Базы данных",
                "ИКБО-01-23",
                "Практическая №2 · Проектирование схемы данных",
                date(2026, 12, 5),
                date(2026, 12, 22),
                SubmissionFormat.FILE,
                [
                    ("Схема содержит не менее пяти связанных таблиц", None),
                    ("Схема приведена к третьей нормальной форме", None),
                    ("Для каждой таблицы указаны первичные и внешние ключи", None),
                    ("Описаны три типовых запроса к данным", None),
                ],
                [
                    ("Почему выбрана именно такая степень нормализации?", "Баланс избыточности и сложности запросов."),
                    ("Где в схеме связь «многие ко многим» и как она реализована?", "Через связующую таблицу."),
                    ("Какие индексы вы бы добавили и для каких запросов?", "Индексы по внешним ключам и фильтрам."),
                ],
                methodology=("pr2_zadanie.pdf", 3),
            ),
            semester,
        )
        if pr2 is None:
            report.skipped.append("Практическая №2")
        else:
            report.assignments += 1
            students = [
                s
                for s in await self._students(await self._group("ИКБО-01-23"))
                if s.login not in {"student", "student2"}
            ]
            report.submissions += await self._fill(
                pr2, students[:8], submit_days=[date(2026, 12, d) for d in (9, 10, 11)], graded=False
            )

        # Операционные системы · ИКБО-01-23 (screen С1: «Всё сдано, 4 работы») ------------------
        os_works = [
            ("Практическая №1 · Процессы и потоки", date(2026, 9, 7), date(2026, 9, 25)),
            ("Практическая №2 · Планирование процессов", date(2026, 9, 28), date(2026, 10, 16)),
            ("Практическая №3 · Синхронизация", date(2026, 10, 19), date(2026, 11, 6)),
            ("Практическая №4 · Управление памятью", date(2026, 11, 9), date(2026, 11, 27)),
        ]
        for title, created, deadline in os_works:
            ctx = await self._assignment(
                WorkSpec(
                    "teacher_os",
                    "Операционные системы",
                    "ИКБО-01-23",
                    title,
                    created,
                    deadline,
                    SubmissionFormat.FILE,
                    [("Отчёт содержит цель, ход работы и выводы", None), ("Приведён код и результаты запуска", None)],
                ),
                semester,
            )
            if ctx is None:
                report.skipped.append(title)
                continue
            report.assignments += 1
            students = await self._students(await self._group("ИКБО-01-23"))
            report.submissions += await self._fill(
                ctx, students, submit_days=[deadline - timedelta(days=d) for d in (1, 3, 5)], graded=True
            )

        await self._uow.commit()
        if alekseev_chat_attempt is not None:
            await self._seed_chat(alekseev_chat_attempt)
        logger.info("demo_built", assignments=report.assignments, submissions=report.submissions)
        return report

    async def _seed_chat(self, attempt: SubmissionAttempt) -> None:
        """Screen 7: one teacher question in the agent chat. Only with the fake agent client."""
        if self._settings.agent_client is not AgentClientKind.FAKE:
            return
        session_id = await self._agents.create_submission_chat(attempt.id, None)
        chat = AgentChat(kind=ChatKind.SUBMISSION, attempt_id=attempt.id, agent_session_id=session_id)
        self._uow.agent_chats.add(chat)
        await self._uow.commit()
        payload = SubmissionChatInput(attempt_id=attempt.id, text="Запусти тесты и покажи покрытие по модулям.")
        async for _ in self._agents.stream_submission_message(session_id, payload, f"demo:chat:{uuid.uuid4()}"):
            pass
