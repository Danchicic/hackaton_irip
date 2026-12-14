from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from skillproof.application.interfaces.health import HealthChecker
from skillproof.presentation.api.schemas.common import HealthStatus

router = APIRouter(prefix="/api", tags=["health"], route_class=DishkaRoute)


@router.get(
    "/health",
    operation_id="getHealth",
    summary="Проверка БД, Redis и хранилища",
    responses={503: {"model": HealthStatus}},
)
async def health(service: FromDishka[HealthChecker]) -> JSONResponse:
    components = await service.check()
    ok = all(value == "ok" for value in components.values())
    body = HealthStatus(status="ok" if ok else "degraded", components=components)
    return JSONResponse(body.model_dump(), status_code=200 if ok else 503)
