import uuid
from typing import Annotated

from dishka.integrations.fastapi import DishkaRoute, FromDishka
from fastapi import APIRouter, File, Form, UploadFile, status
from fastapi.responses import RedirectResponse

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
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    summary="Проверка прав и редирект на presigned-ссылку (TTL 5 минут)",
    response_class=RedirectResponse,
    responses={307: {"description": "Redirect to the presigned URL"}},
)
async def download(file_id: uuid.UUID, actor: Actor, files: FromDishka[FileService]) -> RedirectResponse:
    url = await files.download_url(actor, file_id)
    return RedirectResponse(url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
