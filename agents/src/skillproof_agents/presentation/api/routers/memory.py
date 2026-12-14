"""Teacher memory rules. teacher_id and discipline_id are mandatory filters."""

from typing import Annotated, Any
from uuid import UUID

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, Query, Response, status

from skillproof_agents.application.dto import MemoryRuleCreate, MemoryRuleUpdate
from skillproof_agents.application.memory.service import MemoryService
from skillproof_agents.presentation.api.deps import ServiceAuth

router = APIRouter(prefix="/memory/rules", tags=["memory"], dependencies=[ServiceAuth], route_class=DishkaRoute)

TeacherId = Annotated[str, Query(min_length=1, max_length=200)]
DisciplineId = Annotated[str, Query(min_length=1, max_length=200)]


@router.get("")
async def list_rules(
    teacher_id: TeacherId,
    discipline_id: DisciplineId,
    memory: FromDishka[MemoryService],
    include_inactive: bool = False,
) -> dict[str, Any]:
    rules = await memory.list_rules(teacher_id, discipline_id, include_inactive=include_inactive)
    return {"items": [r.to_public() for r in rules]}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_rule(body: MemoryRuleCreate, response: Response, memory: FromDishka[MemoryService]) -> dict[str, Any]:
    rule, created = await memory.create(body)
    if not created:
        response.status_code = status.HTTP_200_OK
    return rule.to_public()


@router.get("/{rule_id}")
async def get_rule(
    rule_id: UUID, teacher_id: TeacherId, discipline_id: DisciplineId, memory: FromDishka[MemoryService]
) -> dict[str, Any]:
    return (await memory.get(rule_id, teacher_id, discipline_id)).to_public()


@router.patch("/{rule_id}")
async def update_rule(
    rule_id: UUID,
    body: MemoryRuleUpdate,
    teacher_id: TeacherId,
    discipline_id: DisciplineId,
    memory: FromDishka[MemoryService],
) -> dict[str, Any]:
    return (await memory.update(rule_id, teacher_id, discipline_id, body)).to_public()


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(
    rule_id: UUID, teacher_id: TeacherId, discipline_id: DisciplineId, memory: FromDishka[MemoryService]
) -> Response:
    await memory.delete(rule_id, teacher_id, discipline_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
