import uuid
from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Header, Response, status
from fastapi.responses import PlainTextResponse

from skillproof.application.dto.submissions import SubmitInput
from skillproof.application.interfaces.queries import StudentQueries
from skillproof.application.submissions.service import SubmissionService
from skillproof.domain.submissions.entities import StageCode
from skillproof.presentation.api.deps import Student
from skillproof.presentation.api.schemas.common import ERROR_RESPONSES
from skillproof.presentation.api.schemas.student import (
    StudentAssignment,
    StudentDisciplineAssignments,
    StudentDisciplineList,
    StudentSubmission,
    SubmissionCreate,
)

router = APIRouter(prefix="/api/student", tags=["student"], route_class=DishkaRoute, responses=ERROR_RESPONSES)

Queries = FromDishka[StudentQueries]

IDEMPOTENCY_KEY_HELP = (
    "Ключ операции «сдать» (UUID клиента). Повтор с тем же ключом — после двойного нажатия или обрыва связи — "
    "не создаёт новую попытку, а возвращает созданную (`Idempotent-Replayed: true`). Осознанная пересдача — новый ключ"
)
Submissions = FromDishka[SubmissionService]


@router.get("/disciplines", operation_id="listStudentDisciplines", summary="Мои предметы (экран С1)")
async def list_disciplines(student: Student, queries: Queries) -> StudentDisciplineList:
    return StudentDisciplineList.model_validate({"items": await queries.disciplines(student.user_id)})


@router.get(
    "/disciplines/{discipline_id}/assignments",
    operation_id="listStudentDisciplineAssignments",
    summary="Работы по предмету (экраны С2, С2а)",
)
async def discipline_assignments(
    discipline_id: uuid.UUID, student: Student, queries: Queries
) -> StudentDisciplineAssignments:
    return StudentDisciplineAssignments.model_validate(
        await queries.discipline_assignments(student.user_id, discipline_id)
    )


@router.get(
    "/assignments/{assignment_id}", operation_id="getStudentAssignment", summary="Практическая работа (экраны С3, С3а)"
)
async def get_assignment(assignment_id: uuid.UUID, student: Student, queries: Queries) -> StudentAssignment:
    return StudentAssignment.model_validate(await queries.assignment(student.user_id, assignment_id))


@router.post(
    "/assignments/{assignment_id}/submissions",
    operation_id="submitWork",
    status_code=status.HTTP_201_CREATED,
    summary="Сдать работу: `repo_url` или `file_id` (экраны С4, С4а)",
)
async def submit(
    assignment_id: uuid.UUID,
    body: SubmissionCreate,
    student: Student,
    submissions: Submissions,
    queries: Queries,
    response: Response,
    idempotency_key: Annotated[
        str | None, Header(min_length=8, max_length=100, description=IDEMPOTENCY_KEY_HELP)
    ] = None,
) -> StudentSubmission:
    result = await submissions.submit(
        student.user_id,
        assignment_id,
        SubmitInput(
            repo_url=body.repo_url, file_id=body.file_id, comment=body.comment, idempotency_key=idempotency_key
        ),
    )
    if result.replayed:
        response.headers["Idempotent-Replayed"] = "true"
    return StudentSubmission.model_validate(await queries.submission(student.user_id, assignment_id))


@router.get(
    "/assignments/{assignment_id}/submission",
    operation_id="getStudentSubmission",
    summary="Текущая попытка, пайплайн, вопросы, замечания, оценка (экраны С5, С5а)",
)
async def get_submission(assignment_id: uuid.UUID, student: Student, queries: Queries) -> StudentSubmission:
    return StudentSubmission.model_validate(await queries.submission(student.user_id, assignment_id))


@router.get(
    "/assignments/{assignment_id}/submission/pipeline/stages/{code}/log",
    operation_id="getPipelineStageLog",
    summary="Полный лог этапа",
    response_class=PlainTextResponse,
    responses={200: {"content": {"text/plain": {"schema": {"type": "string"}}}}},
)
async def stage_log(
    assignment_id: uuid.UUID, code: StageCode, student: Student, submissions: Submissions
) -> PlainTextResponse:
    return PlainTextResponse(await submissions.stage_log(student.user_id, assignment_id, code))


@router.post(
    "/assignments/{assignment_id}/submission/pipeline/rerun",
    operation_id="rerunPipeline",
    status_code=status.HTTP_202_ACCEPTED,
    summary="«Запустить заново»: новый запуск пайплайна для той же попытки",
)
async def rerun_pipeline(
    assignment_id: uuid.UUID, student: Student, submissions: Submissions, queries: Queries
) -> StudentSubmission:
    await submissions.rerun_pipeline(student.user_id, assignment_id)
    return StudentSubmission.model_validate(await queries.submission(student.user_id, assignment_id))
