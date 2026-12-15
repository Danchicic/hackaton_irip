import uuid
from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Query, status

from skillproof.application.assignments.chat import AssignmentChatService
from skillproof.application.assignments.drafts import AssignmentDraftService
from skillproof.application.dto.assignments import (
    AssignmentListFilter,
    CreateAssignmentInput,
    PatchDraftInput,
    PatchQuestionInput,
    PatchRequirementInput,
    QuestionInput,
    ReplaceDraftInput,
    RequirementInput,
)
from skillproof.application.dto.submissions import SubmissionSortSpec
from skillproof.application.interfaces.queries import TeacherAssignmentQueries
from skillproof.application.reviews.similarity import SimilarityService
from skillproof.domain.assignments.entities import AssignmentStatus
from skillproof.presentation.api.deps import Teacher
from skillproof.presentation.api.schemas.common import ERROR_RESPONSES
from skillproof.presentation.api.schemas.teacher import (
    AssignmentChatMessageCreate,
    AssignmentCreate,
    AssignmentDraft,
    AssignmentSortField,
    AssignmentSubmissionList,
    ChatAccepted,
    ChatHistory,
    DraftPatch,
    DraftReplace,
    DraftSaveResult,
    PublishResult,
    Question,
    QuestionCreate,
    QuestionPatch,
    QuestionsGenerate,
    Requirement,
    RequirementCreate,
    RequirementList,
    RequirementOrder,
    RequirementPatch,
    Scenario,
    ScenarioList,
    SimilarityReport,
    SimilarityRunResult,
    SortOrder,
    SubmissionSortField,
    TeacherAssignmentDetail,
    TeacherAssignmentList,
    TeacherFilters,
    TeachingLoad,
)

router = APIRouter(
    prefix="/api/teacher", tags=["teacher-assignments"], route_class=DishkaRoute, responses=ERROR_RESPONSES
)

Queries = FromDishka[TeacherAssignmentQueries]
Drafts = FromDishka[AssignmentDraftService]


# --- 5.2 -----------------------------------------------------------------------------------------


@router.get("/assignments", operation_id="listTeacherAssignments", summary="Работы преподавателя (экраны 1, 1а)")
async def list_assignments(
    teacher: Teacher,
    queries: Queries,
    q: Annotated[str | None, Query(max_length=200, description="Поиск по названию, группе, дисциплине")] = None,
    status_: Annotated[AssignmentStatus | None, Query(alias="status")] = None,
    discipline_id: uuid.UUID | None = None,
    group_id: Annotated[list[uuid.UUID] | None, Query(description="Можно несколько")] = None,
    sort: AssignmentSortField = "created_at",
    order: SortOrder = "desc",
    limit: Annotated[int, Query(ge=0, le=200, description="`limit=0` — только `total`")] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TeacherAssignmentList:
    flt = AssignmentListFilter(
        teacher_id=teacher.user_id,
        q=q or None,
        status=status_,
        discipline_id=discipline_id,
        group_ids=group_id or [],
        sort=sort,
        order=order,
        limit=limit,
        offset=offset,
    )
    return TeacherAssignmentList.model_validate(await queries.list_assignments(flt))


@router.get("/filters", operation_id="getTeacherFilters", summary="Значения панели фильтров (экран 1а)")
async def filters(teacher: Teacher, queries: Queries) -> TeacherFilters:
    return TeacherFilters.model_validate(await queries.filters(teacher.user_id))


@router.delete(
    "/assignments/{assignment_id}",
    operation_id="deleteAssignment",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить работу: опубликованную — мягко, неопубликованную — полностью",
)
async def delete_assignment(assignment_id: uuid.UUID, teacher: Teacher, drafts: Drafts) -> None:
    await drafts.delete_assignment(teacher.user_id, assignment_id)


# --- 5.3 мастер ----------------------------------------------------------------------------------


@router.get("/teaching-load", operation_id="getTeachingLoad", summary="Дисциплины и группы для выпадающих списков")
async def teaching_load(teacher: Teacher, queries: Queries) -> TeachingLoad:
    return TeachingLoad.model_validate(await queries.teaching_load(teacher.user_id))


@router.post(
    "/assignments",
    operation_id="createAssignment",
    status_code=status.HTTP_201_CREATED,
    summary="«Далее» на шаге 1: создать задание и черновик",
)
async def create_assignment(
    body: AssignmentCreate, teacher: Teacher, drafts: Drafts, queries: Queries
) -> AssignmentDraft:
    assignment_id = await drafts.create(
        teacher.user_id,
        CreateAssignmentInput(
            title=body.title,
            discipline_id=body.discipline_id,
            group_id=body.group_id,
            deadline_date=body.deadline_date,
            submission_format=body.submission_format,
            methodology_file_id=body.methodology_file_id,
            template_file_id=body.template_file_id,
            feedback_mode=body.feedback_mode,
        ),
    )
    return AssignmentDraft.model_validate(await queries.draft(teacher.user_id, assignment_id))


@router.get("/assignments/{assignment_id}/draft", operation_id="getDraft", summary="Полный черновик")
async def get_draft(assignment_id: uuid.UUID, teacher: Teacher, queries: Queries) -> AssignmentDraft:
    return AssignmentDraft.model_validate(await queries.draft(teacher.user_id, assignment_id))


@router.post(
    "/assignments/{assignment_id}/draft",
    operation_id="openEditDraft",
    summary="Открыть экран 6а: вернуть черновик правки или создать его из опубликованной версии (идемпотентно)",
)
async def open_edit_draft(
    assignment_id: uuid.UUID, teacher: Teacher, drafts: Drafts, queries: Queries
) -> AssignmentDraft:
    await drafts.open_edit_draft(teacher.user_id, assignment_id)
    return AssignmentDraft.model_validate(await queries.draft(teacher.user_id, assignment_id))


@router.patch(
    "/assignments/{assignment_id}/draft",
    operation_id="patchDraft",
    summary="Изменить поля шага 1 и `open_pool_visible`",
)
async def patch_draft(
    assignment_id: uuid.UUID, body: DraftPatch, teacher: Teacher, drafts: Drafts, queries: Queries
) -> AssignmentDraft:
    await drafts.patch_draft(
        teacher.user_id,
        assignment_id,
        PatchDraftInput(provided=frozenset(body.model_fields_set), **body.model_dump()),
    )
    return AssignmentDraft.model_validate(await queries.draft(teacher.user_id, assignment_id))


@router.put(
    "/assignments/{assignment_id}/draft",
    operation_id="replaceDraft",
    summary="Полная замена черновика; с `publish: true` — публикация в той же транзакции",
)
async def replace_draft(
    assignment_id: uuid.UUID, body: DraftReplace, teacher: Teacher, drafts: Drafts, queries: Queries
) -> DraftSaveResult:
    published = await drafts.replace_draft(
        teacher.user_id,
        assignment_id,
        ReplaceDraftInput(
            title=body.title,
            discipline_id=body.discipline_id,
            group_id=body.group_id,
            deadline_date=body.deadline_date,
            submission_format=body.submission_format,
            methodology_file_id=body.methodology_file_id,
            template_file_id=body.template_file_id,
            open_pool_visible=body.open_pool_visible,
            feedback_mode=body.feedback_mode,
            requirements=[RequirementInput(**r.model_dump()) for r in body.requirements],
            questions=[QuestionInput(**q.model_dump()) for q in body.questions],
            publish=body.publish,
        ),
    )
    draft = None if published else await queries.draft(teacher.user_id, assignment_id)
    return DraftSaveResult.model_validate({"assignment_id": assignment_id, "published": published, "draft": draft})


@router.delete(
    "/assignments/{assignment_id}/draft",
    operation_id="discardDraft",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="«Отмена» на экране 6а: удалить черновик правки",
)
async def discard_draft(assignment_id: uuid.UUID, teacher: Teacher, drafts: Drafts) -> None:
    await drafts.discard_draft(teacher.user_id, assignment_id)


@router.post(
    "/assignments/{assignment_id}/draft/requirements",
    operation_id="addRequirement",
    status_code=status.HTTP_201_CREATED,
    summary="Добавить требование (экран 3а)",
)
async def add_requirement(
    assignment_id: uuid.UUID, body: RequirementCreate, teacher: Teacher, drafts: Drafts
) -> Requirement:
    entity = await drafts.add_requirement(teacher.user_id, assignment_id, RequirementInput(**body.model_dump()))
    return Requirement.model_validate(entity)


@router.put(
    "/assignments/{assignment_id}/draft/requirements/order",
    operation_id="reorderRequirements",
    summary="Порядок требований",
)
async def reorder_requirements(
    assignment_id: uuid.UUID, body: RequirementOrder, teacher: Teacher, drafts: Drafts
) -> RequirementList:
    items = await drafts.reorder_requirements(teacher.user_id, assignment_id, body.ids)
    return RequirementList.model_validate({"items": items})


@router.patch(
    "/assignments/{assignment_id}/draft/requirements/{requirement_id}",
    operation_id="updateRequirement",
    summary="Изменить требование",
)
async def update_requirement(
    assignment_id: uuid.UUID, requirement_id: uuid.UUID, body: RequirementPatch, teacher: Teacher, drafts: Drafts
) -> Requirement:
    entity = await drafts.update_requirement(
        teacher.user_id,
        assignment_id,
        requirement_id,
        PatchRequirementInput(provided=frozenset(body.model_fields_set), **body.model_dump()),
    )
    return Requirement.model_validate(entity)


@router.delete(
    "/assignments/{assignment_id}/draft/requirements/{requirement_id}",
    operation_id="deleteRequirement",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить требование",
)
async def delete_requirement(
    assignment_id: uuid.UUID, requirement_id: uuid.UUID, teacher: Teacher, drafts: Drafts
) -> None:
    await drafts.delete_requirement(teacher.user_id, assignment_id, requirement_id)


@router.post(
    "/assignments/{assignment_id}/draft/questions",
    operation_id="addQuestion",
    status_code=status.HTTP_201_CREATED,
    summary="Добавить вопрос (`kind=open|closed`)",
)
async def add_question(assignment_id: uuid.UUID, body: QuestionCreate, teacher: Teacher, drafts: Drafts) -> Question:
    entity = await drafts.add_question(teacher.user_id, assignment_id, QuestionInput(**body.model_dump()))
    return Question.model_validate(entity)


@router.post(
    "/assignments/{assignment_id}/draft/questions/generate",
    operation_id="generateQuestions",
    status_code=status.HTTP_202_ACCEPTED,
    summary="«Сгенерировать ещё»: события идут в канал `chat:{chat_id}`",
)
async def generate_questions(
    assignment_id: uuid.UUID, body: QuestionsGenerate, teacher: Teacher, chat: FromDishka[AssignmentChatService]
) -> ChatAccepted:
    result = await chat.generate_questions(
        teacher.user_id, assignment_id, body.kind, body.count, body.client_message_id
    )
    return ChatAccepted.model_validate(result)


@router.patch(
    "/assignments/{assignment_id}/draft/questions/{question_id}",
    operation_id="updateQuestion",
    summary="Изменить вопрос",
)
async def update_question(
    assignment_id: uuid.UUID, question_id: uuid.UUID, body: QuestionPatch, teacher: Teacher, drafts: Drafts
) -> Question:
    entity = await drafts.update_question(
        teacher.user_id,
        assignment_id,
        question_id,
        PatchQuestionInput(provided=frozenset(body.model_fields_set), **body.model_dump()),
    )
    return Question.model_validate(entity)


@router.delete(
    "/assignments/{assignment_id}/draft/questions/{question_id}",
    operation_id="deleteQuestion",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить вопрос",
)
async def delete_question(assignment_id: uuid.UUID, question_id: uuid.UUID, teacher: Teacher, drafts: Drafts) -> None:
    await drafts.delete_question(teacher.user_id, assignment_id, question_id)


@router.get(
    "/assignments/{assignment_id}/draft/chat/messages",
    operation_id="getAssignmentChat",
    summary="История чата с AssignmentAgent; создаёт чат при первом обращении",
)
async def get_assignment_chat(
    assignment_id: uuid.UUID, teacher: Teacher, chat: FromDishka[AssignmentChatService]
) -> ChatHistory:
    return ChatHistory.model_validate(await chat.history(teacher.user_id, assignment_id))


@router.post(
    "/assignments/{assignment_id}/draft/chat/messages",
    operation_id="sendAssignmentChatMessage",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Сообщение AssignmentAgent; ход работы и ответ — в канале `chat:{chat_id}`",
)
async def send_assignment_chat_message(
    assignment_id: uuid.UUID,
    body: AssignmentChatMessageCreate,
    teacher: Teacher,
    chat: FromDishka[AssignmentChatService],
) -> ChatAccepted:
    result = await chat.send_message(
        teacher.user_id, assignment_id, body.text, body.use_methodology, body.use_memory, body.client_message_id
    )
    return ChatAccepted.model_validate(result)


@router.post(
    "/assignments/{assignment_id}/publish",
    operation_id="publishAssignment",
    summary="«Опубликовать студентам»: проверка полноты и публикация черновика",
)
async def publish(assignment_id: uuid.UUID, teacher: Teacher, drafts: Drafts) -> PublishResult:
    return PublishResult.model_validate(await drafts.publish(teacher.user_id, assignment_id))


# --- 5.4 работа ----------------------------------------------------------------------------------


@router.get(
    "/assignments/{assignment_id}", operation_id="getTeacherAssignment", summary="Заголовок и счётчики работы (экран 6)"
)
async def get_assignment(assignment_id: uuid.UUID, teacher: Teacher, queries: Queries) -> TeacherAssignmentDetail:
    return TeacherAssignmentDetail.model_validate(await queries.detail(teacher.user_id, assignment_id))


@router.get(
    "/assignments/{assignment_id}/submissions",
    operation_id="listAssignmentSubmissions",
    summary="Все студенты группы, включая не сдавших (экран 6)",
)
async def list_submissions(
    assignment_id: uuid.UUID,
    teacher: Teacher,
    queries: Queries,
    sort: SubmissionSortField = "student",
    order: SortOrder = "asc",
) -> AssignmentSubmissionList:
    page = await queries.submissions(teacher.user_id, assignment_id, SubmissionSortSpec(sort=sort, order=order))
    return AssignmentSubmissionList.model_validate(page)


@router.get("/assignments/{assignment_id}/scenarios", operation_id="listScenarios", summary="Сценарии проверок версии")
async def list_scenarios(assignment_id: uuid.UUID, teacher: Teacher, queries: Queries) -> ScenarioList:
    return ScenarioList.model_validate({"items": await queries.scenarios(teacher.user_id, assignment_id)})


@router.post(
    "/assignments/{assignment_id}/scenarios/{scenario_id}/approve",
    operation_id="approveScenario",
    summary="Утвердить черновик сценария из чата AssistantAgent",
)
async def approve_scenario(
    assignment_id: uuid.UUID, scenario_id: uuid.UUID, teacher: Teacher, drafts: Drafts
) -> Scenario:
    return Scenario.model_validate(await drafts.approve_scenario(teacher.user_id, assignment_id, scenario_id))


Similarity = FromDishka[SimilarityService]


@router.get(
    "/assignments/{assignment_id}/similarity",
    operation_id="getSimilarityReport",
    summary="Пары похожих сдач с совпавшими фрагментами (шаблон исключён). Сигнал для защиты, не вывод",
)
async def get_similarity(assignment_id: uuid.UUID, teacher: Teacher, queries: Queries) -> SimilarityReport:
    return SimilarityReport.model_validate(await queries.similarity(teacher.user_id, assignment_id))


@router.post(
    "/assignments/{assignment_id}/similarity/run",
    operation_id="runSimilarity",
    summary="«Запустить сравнение»: пересчитать сходство всех текущих сдач работы",
)
async def run_similarity(assignment_id: uuid.UUID, teacher: Teacher, similarity: Similarity) -> SimilarityRunResult:
    return SimilarityRunResult(compared=await similarity.compute_assignment(teacher.user_id, assignment_id))
