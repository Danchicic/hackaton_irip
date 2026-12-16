import uuid

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, status

from skillproof.application.detection.service import AiDetectionService
from skillproof.application.interfaces.queries import TeacherSubmissionQueries
from skillproof.application.memory.profile import ProfileService
from skillproof.application.memory.service import MemoryService
from skillproof.application.reviews.source import SubmissionSourceService
from skillproof.application.reviews.submission_chat import SubmissionChatService
from skillproof.application.reviews.teacher_review import TeacherReviewService
from skillproof.presentation.api.deps import Teacher
from skillproof.presentation.api.schemas.common import ERROR_RESPONSES
from skillproof.presentation.api.schemas.teacher import (
    AiDetectionInput,
    AiDetectionRerunAccepted,
    AttemptHistory,
    ChatAccepted,
    ChatHistory,
    FeedbackItem,
    FeedbackList,
    FeedbackPatch,
    GenerationAccepted,
    GradeInfo,
    GradeUpdate,
    IndividualQuestion,
    IndividualQuestionList,
    IndividualQuestionPatch,
    MemoryRule,
    MemoryRuleCreate,
    MemoryRuleList,
    MemoryRulePatch,
    Preference,
    PreferenceList,
    PreferencePatch,
    ReviewRerunAccepted,
    SourceFile,
    SourceTree,
    SubmissionChatMessageCreate,
    SubmissionQuestionList,
    TeacherSubmission,
    VisibilityUpdate,
)

router = APIRouter(
    prefix="/api/teacher", tags=["teacher-submissions"], route_class=DishkaRoute, responses=ERROR_RESPONSES
)

Queries = FromDishka[TeacherSubmissionQueries]
Review = FromDishka[TeacherReviewService]


@router.get(
    "/submissions/{submission_id}",
    operation_id="getTeacherSubmission",
    summary="Текущая попытка, метрики и отчёт (экран 7)",
)
async def get_submission(submission_id: uuid.UUID, teacher: Teacher, queries: Queries) -> TeacherSubmission:
    return TeacherSubmission.model_validate(await queries.detail(teacher.user_id, submission_id))


@router.get(
    "/submissions/{submission_id}/attempts", operation_id="listSubmissionAttempts", summary="История попыток и отчётов"
)
async def list_attempts(submission_id: uuid.UUID, teacher: Teacher, queries: Queries) -> AttemptHistory:
    return AttemptHistory.model_validate({"items": await queries.attempts(teacher.user_id, submission_id)})


@router.get(
    "/submissions/{submission_id}/questions",
    operation_id="listSubmissionQuestions",
    summary="«Предварительные вопросы и ответы»: вопросы задания с эталонными ответами",
)
async def list_questions(submission_id: uuid.UUID, teacher: Teacher, queries: Queries) -> SubmissionQuestionList:
    return SubmissionQuestionList.model_validate({"items": await queries.questions(teacher.user_id, submission_id)})


@router.get(
    "/submissions/{submission_id}/individual-questions",
    operation_id="listIndividualQuestions",
    summary="«Вопросы по работе студента»",
)
async def list_individual_questions(
    submission_id: uuid.UUID, teacher: Teacher, queries: Queries
) -> IndividualQuestionList:
    return IndividualQuestionList.model_validate(await queries.individual_questions(teacher.user_id, submission_id))


@router.post(
    "/submissions/{submission_id}/individual-questions/visibility",
    operation_id="setIndividualQuestionsVisibility",
    summary="Показать или скрыть студенту все вопросы",
)
async def set_questions_visibility(
    submission_id: uuid.UUID, body: VisibilityUpdate, teacher: Teacher, review: Review, queries: Queries
) -> IndividualQuestionList:
    await review.set_questions_visibility(teacher.user_id, submission_id, body.visible)
    return IndividualQuestionList.model_validate(await queries.individual_questions(teacher.user_id, submission_id))


@router.post(
    "/submissions/{submission_id}/individual-questions/generate",
    operation_id="generateIndividualQuestions",
    status_code=status.HTTP_202_ACCEPTED,
    summary="«Сгенерировать ещё»; итог — событие `individual_questions.updated`",
)
async def generate_individual_questions(
    submission_id: uuid.UUID, teacher: Teacher, review: Review
) -> GenerationAccepted:
    request_id = await review.generate_questions(teacher.user_id, submission_id)
    return GenerationAccepted(request_id=request_id)


@router.patch(
    "/submissions/{submission_id}/individual-questions/{question_id}",
    operation_id="updateIndividualQuestion",
    summary="Правка текста и видимости вопроса",
)
async def update_individual_question(
    submission_id: uuid.UUID, question_id: uuid.UUID, body: IndividualQuestionPatch, teacher: Teacher, review: Review
) -> IndividualQuestion:
    entity = await review.update_question(
        teacher.user_id, submission_id, question_id, body.text, body.visible_to_student
    )
    return IndividualQuestion.model_validate(entity)


@router.get("/submissions/{submission_id}/feedback", operation_id="listFeedback", summary="Замечания студенту")
async def list_feedback(submission_id: uuid.UUID, teacher: Teacher, queries: Queries) -> FeedbackList:
    return FeedbackList.model_validate({"items": await queries.feedback(teacher.user_id, submission_id)})


@router.post(
    "/submissions/{submission_id}/feedback/visibility",
    operation_id="setFeedbackVisibility",
    summary="Показать или скрыть студенту все замечания",
)
async def set_feedback_visibility(
    submission_id: uuid.UUID, body: VisibilityUpdate, teacher: Teacher, review: Review, queries: Queries
) -> FeedbackList:
    await review.set_feedback_visibility(teacher.user_id, submission_id, body.visible)
    return FeedbackList.model_validate({"items": await queries.feedback(teacher.user_id, submission_id)})


@router.patch(
    "/submissions/{submission_id}/feedback/{feedback_id}",
    operation_id="updateFeedback",
    summary="Правка текста и видимости замечания",
)
async def update_feedback(
    submission_id: uuid.UUID,
    feedback_id: uuid.UUID,
    body: FeedbackPatch,
    teacher: Teacher,
    review: Review,
    queries: Queries,
) -> FeedbackItem:
    await review.update_feedback(teacher.user_id, submission_id, feedback_id, body.text, body.visible_to_student)
    items = await queries.feedback(teacher.user_id, submission_id)
    return FeedbackItem.model_validate(next(item for item in items if item.id == feedback_id))


@router.put("/submissions/{submission_id}/grade", operation_id="setGrade", summary="Оценка 1–5 и комментарий")
async def set_grade(submission_id: uuid.UUID, body: GradeUpdate, teacher: Teacher, review: Review) -> GradeInfo:
    return GradeInfo.model_validate(await review.grade(teacher.user_id, submission_id, body.value, body.comment))


@router.post(
    "/submissions/{submission_id}/review/rerun",
    operation_id="rerunReview",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Повторная проверка ReviewAgent",
)
async def rerun_review(submission_id: uuid.UUID, teacher: Teacher, review: Review) -> ReviewRerunAccepted:
    run = await review.rerun_review(teacher.user_id, submission_id)
    return ReviewRerunAccepted(review_run_id=run.id, status=run.status)


@router.post(
    "/submissions/{submission_id}/ai-detection/rerun",
    operation_id="rerunAiDetection",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Повторить расчёт вероятности ИИ-генерации по сохранённому входу; итог — `ai_detection.updated`",
)
async def rerun_ai_detection(
    submission_id: uuid.UUID, teacher: Teacher, detection: FromDishka[AiDetectionService]
) -> AiDetectionRerunAccepted:
    return AiDetectionRerunAccepted(status=await detection.rerun(teacher.user_id, submission_id))


@router.get(
    "/submissions/{submission_id}/ai-detection/input",
    operation_id="getAiDetectionInput",
    summary="Подготовленный вход детектора текущей попытки (проверка расчёта)",
)
async def get_ai_detection_input(
    submission_id: uuid.UUID, teacher: Teacher, detection: FromDishka[AiDetectionService]
) -> AiDetectionInput:
    return AiDetectionInput.model_validate(await detection.prepared_input(teacher.user_id, submission_id))


@router.get(
    "/submissions/{submission_id}/chat/messages",
    operation_id="getSubmissionChat",
    summary="История чата с AssistantAgent по текущей попытке; создаёт чат при первом обращении",
)
async def get_submission_chat(
    submission_id: uuid.UUID, teacher: Teacher, chat: FromDishka[SubmissionChatService]
) -> ChatHistory:
    return ChatHistory.model_validate(await chat.history(teacher.user_id, submission_id))


@router.post(
    "/submissions/{submission_id}/chat/messages",
    operation_id="sendSubmissionChatMessage",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Сообщение AssistantAgent; ход работы — в канале `chat:{chat_id}`",
)
async def send_submission_chat_message(
    submission_id: uuid.UUID,
    body: SubmissionChatMessageCreate,
    teacher: Teacher,
    chat: FromDishka[SubmissionChatService],
) -> ChatAccepted:
    result = await chat.send_message(teacher.user_id, submission_id, body.text, body.client_message_id)
    return ChatAccepted.model_validate(result)


# --- память преподавателя (экрана нет, только API) -----------------------------------------------


@router.get("/memory", operation_id="listMemoryRules", summary="Правила памяти по дисциплине")
async def list_memory(discipline_id: uuid.UUID, teacher: Teacher, memory: FromDishka[MemoryService]) -> MemoryRuleList:
    return MemoryRuleList.model_validate({"items": await memory.list_rules(teacher.user_id, discipline_id)})


@router.post(
    "/memory", operation_id="createMemoryRule", status_code=status.HTTP_201_CREATED, summary="Добавить правило памяти"
)
async def create_memory(body: MemoryRuleCreate, teacher: Teacher, memory: FromDishka[MemoryService]) -> MemoryRule:
    return MemoryRule.model_validate(await memory.create_rule(teacher.user_id, body.discipline_id, body.text))


@router.patch("/memory/{rule_id}", operation_id="updateMemoryRule", summary="Изменить правило памяти")
async def update_memory(
    rule_id: str, body: MemoryRulePatch, teacher: Teacher, memory: FromDishka[MemoryService]
) -> MemoryRule:
    return MemoryRule.model_validate(await memory.update_rule(teacher.user_id, body.discipline_id, rule_id, body.text))


@router.delete(
    "/memory/{rule_id}",
    operation_id="deleteMemoryRule",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить правило памяти",
)
async def delete_memory(
    rule_id: str, discipline_id: uuid.UUID, teacher: Teacher, memory: FromDishka[MemoryService]
) -> None:
    await memory.delete_rule(teacher.user_id, discipline_id, rule_id)


# --- профиль преподавателя: выведенные предпочтения ---------------------------------------------


@router.get("/profile/preferences", operation_id="listPreferences", summary="Предпочтения из профиля")
async def list_preferences(teacher: Teacher, profile: FromDishka[ProfileService]) -> PreferenceList:
    return PreferenceList.model_validate({"items": await profile.list(teacher.user_id)})


@router.patch("/profile/preferences/{preference_id}", operation_id="updatePreference", summary="Исправить предпочтение")
async def update_preference(
    preference_id: str, body: PreferencePatch, teacher: Teacher, profile: FromDishka[ProfileService]
) -> Preference:
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    return Preference.model_validate(await profile.update(teacher.user_id, preference_id, changes))


@router.delete(
    "/profile/preferences/{preference_id}",
    operation_id="deletePreference",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить предпочтение: оно перестаёт влиять на новые черновики",
)
async def delete_preference(preference_id: str, teacher: Teacher, profile: FromDishka[ProfileService]) -> None:
    await profile.delete(teacher.user_id, preference_id)


Sources = FromDishka[SubmissionSourceService]


@router.get(
    "/submissions/{submission_id}/source/tree",
    operation_id="getSubmissionSourceTree",
    summary="Файлы проверенной версии работы (текущая попытка или `attempt_id`)",
)
async def get_source_tree(
    submission_id: uuid.UUID, teacher: Teacher, sources: Sources, attempt_id: uuid.UUID | None = None
) -> SourceTree:
    return SourceTree.model_validate(await sources.tree(teacher.user_id, submission_id, attempt_id))


@router.get(
    "/submissions/{submission_id}/source/file",
    operation_id="getSubmissionSourceFile",
    summary="Текст файла проверенной версии — для перехода от подтверждения к коду",
)
async def get_source_file(
    submission_id: uuid.UUID, path: str, teacher: Teacher, sources: Sources, attempt_id: uuid.UUID | None = None
) -> SourceFile:
    return SourceFile.model_validate(await sources.file(teacher.user_id, submission_id, path, attempt_id))
