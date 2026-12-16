import uuid
from typing import Annotated
from urllib.parse import quote

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, File, Form, UploadFile, status
from fastapi.responses import Response

from skillproof.application.files.service import FileService
from skillproof.domain.common.files import FileKind
from skillproof.presentation.api.deps import Actor
from skillproof.presentation.api.schemas.common import ERROR_RESPONSES, ProblemDetails
from skillproof.presentation.api.schemas.files import FileLimits, UploadedFile

router = APIRouter(prefix="/api/files", tags=["files"], route_class=DishkaRoute, responses=ERROR_RESPONSES)


@router.get("/limits", operation_id="getFileLimits", summary="Допустимые типы и размеры файлов по `kind`")
async def limits(_: Actor, files: FromDishka[FileService]) -> FileLimits:
    return FileLimits.model_validate({"items": files.limits()})


@router.post(
    "",
    operation_id="uploadFile",
    status_code=status.HTTP_201_CREATED,
    summary="Загрузка методички (`methodology`, преподаватель) или работы (`submission`, студент)",
    responses={413: {"model": ProblemDetails}, 415: {"model": ProblemDetails}},
)
async def upload(
    actor: Actor,
    files: FromDishka[FileService],
    file: Annotated[UploadFile, File(description="PDF, DOCX или TXT")],
    kind: Annotated[
        FileKind,
        Form(
            description="`methodology`, `template` (ZIP стартового кода), "
            "`submission` (документ) или `project_archive` (ZIP проекта)"
        ),
    ],
) -> UploadedFile:
    data = await file.read(files.max_size(kind) + 1)
    result = await files.upload(
        actor, kind, file.filename or "file", file.content_type or "application/octet-stream", data
    )
    return UploadedFile.model_validate(result)


@router.get(
    "/{file_id}/download",
    operation_id="downloadFile",
    summary="Проверка прав и содержимое файла (тот же origin, хранилище наружу не публикуется)",
    response_class=Response,
    responses={200: {"description": "File content", "content": {"application/octet-stream": {}}}},
)
async def download(file_id: uuid.UUID, actor: Actor, files: FromDishka[FileService]) -> Response:
    stored, data = await files.download(actor, file_id)
    return Response(
        data,
        media_type=stored.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(stored.original_name)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
