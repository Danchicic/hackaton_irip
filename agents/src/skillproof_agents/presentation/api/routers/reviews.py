"""ReviewAgent: 202 + run_id, the backend polls GET /runs/{run_id}."""

from typing import Any
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, status

from skillproof_agents.application.dto import IndividualQuestionsRequest, ReviewRequest
from skillproof_agents.application.reviews.service import ReviewService
from skillproof_agents.application.runs.service import RunService
from skillproof_agents.presentation.api.deps import IdempotencyKey, ServiceAuth

router = APIRouter(tags=["reviews"], dependencies=[ServiceAuth], route_class=DishkaRoute)


@router.post("/reviews", status_code=status.HTTP_202_ACCEPTED)
async def start_review(body: ReviewRequest, key: IdempotencyKey, reviews: FromDishka[ReviewService]) -> dict[str, Any]:
    run = await reviews.start(key, body)
    return {"run_id": str(run.id), "status": run.status.value}


@router.post("/reviews/{run_id}/questions/generate", status_code=status.HTTP_202_ACCEPTED)
async def generate_individual_questions(
    run_id: UUID,
    key: IdempotencyKey,
    reviews: FromDishka[ReviewService],
    body: IndividualQuestionsRequest | None = None,
) -> dict[str, Any]:
    run = await reviews.start_more_questions(run_id, key, body or IndividualQuestionsRequest())
    return {"run_id": str(run.id), "status": run.status.value}


@router.get("/runs/{run_id}")
async def get_run(run_id: UUID, runs: FromDishka[RunService]) -> dict[str, Any]:
    return await runs.view(run_id)
