"""Teacher preference profile: background update after publication; view, correct and delete for the teacher.

teacher_id is mandatory; subject preferences are listed only for the disciplines the backend passes.
"""

from typing import Annotated, Any

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Query, Response, status

from skillproof_agents.application.dto import PreferenceUpdate, ProfileUpdateRequest
from skillproof_agents.application.profile.service import ProfileService, preference_view
from skillproof_agents.presentation.api.deps import IdempotencyKey, ServiceAuth

router = APIRouter(prefix="/profile", tags=["profile"], dependencies=[ServiceAuth], route_class=DishkaRoute)

TeacherId = Annotated[str, Query(min_length=1, max_length=200)]


@router.post("/updates", status_code=status.HTTP_202_ACCEPTED)
async def start_profile_update(
    body: ProfileUpdateRequest, key: IdempotencyKey, profile: FromDishka[ProfileService]
) -> dict[str, Any]:
    run = await profile.start_update(key, body)
    return {"run_id": str(run.id), "status": run.status.value}


@router.get("/preferences")
async def list_preferences(
    teacher_id: TeacherId,
    profile: FromDishka[ProfileService],
    discipline_id: Annotated[list[str] | None, Query()] = None,
) -> dict[str, Any]:
    items = await profile.list(teacher_id, discipline_id or [])
    return {"items": [preference_view(p) for p in items]}


@router.patch("/preferences/{preference_id}")
async def update_preference(
    preference_id: str, teacher_id: TeacherId, body: PreferenceUpdate, profile: FromDishka[ProfileService]
) -> dict[str, Any]:
    return preference_view(await profile.update(teacher_id, preference_id, body))


@router.delete("/preferences/{preference_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_preference(preference_id: str, teacher_id: TeacherId, profile: FromDishka[ProfileService]) -> Response:
    await profile.delete(teacher_id, preference_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
