"""Starting ReviewAgent runs: POST /reviews and "generate more" individual questions."""

from uuid import UUID

from skillproof_agents.application.dto import IndividualQuestionsRequest, ReviewRequest, dump_request
from skillproof_agents.application.runs.service import RunService
from skillproof_agents.domain.errors import ConflictError, InvalidInputError, NotFoundError
from skillproof_agents.domain.runs import AgentName, AgentRun, RunOperation, RunStatus


class ReviewService:
    def __init__(self, runs: RunService) -> None:
        self._runs = runs

    async def start(self, idempotency_key: str, request: ReviewRequest) -> AgentRun:
        if request.submission_format == "file" and request.document is None:
            raise InvalidInputError("Для файловой сдачи нужен document", code="document.required")
        ids = [r.id for r in request.requirements]
        if len(set(ids)) != len(ids):
            raise InvalidInputError("Идентификаторы требований повторяются", code="requirements.duplicate_id")
        run, _ = await self._runs.create(
            agent=AgentName.REVIEW,
            operation=RunOperation.REVIEW,
            idempotency_key=idempotency_key,
            # The worker needs the sandbox token later; it is scrubbed when the run finishes.
            input=dump_request(request, reveal_secrets=True),
            context={"attempt_id": request.attempt_id},
        )
        return run

    async def start_more_questions(
        self, source_run_id: UUID, idempotency_key: str, request: IndividualQuestionsRequest
    ) -> AgentRun:
        source = await self._runs.get(source_run_id)
        if source.operation is not RunOperation.REVIEW:
            raise NotFoundError("Проверка не найдена", code="run.not_found")
        if source.status not in (RunStatus.COMPLETED, RunStatus.PARTIAL):
            raise ConflictError("Отчёт проверки ещё не готов", code="run.not_ready")
        run, _ = await self._runs.create(
            agent=AgentName.REVIEW,
            operation=RunOperation.INDIVIDUAL_QUESTIONS,
            idempotency_key=idempotency_key,
            input={"source_run_id": str(source_run_id), **request.model_dump(mode="json")},
            context={"source_run_id": str(source_run_id)},
        )
        return run
