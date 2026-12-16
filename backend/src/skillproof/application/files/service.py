import asyncio
import hashlib
import re
import uuid
from datetime import timedelta

import structlog

from skillproof.application.dto.agents import FileLink
from skillproof.application.dto.files import FileLimit, UploadedFileDTO
from skillproof.application.files import sniff
from skillproof.application.files.archive import ArchiveLimits, inspect_archive
from skillproof.application.interfaces.agents import AgentClient
from skillproof.application.interfaces.clock import Clock
from skillproof.application.interfaces.queries import FileAccessQueries
from skillproof.application.interfaces.security import AccessClaims
from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.tasks import INSPECT_FILE, TaskQueue
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.config import Settings
from skillproof.domain.common.errors import (
    AccessDeniedError,
    NotFoundError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
    ValidationError,
)
from skillproof.domain.common.files import FileKind, StoredFile
from skillproof.domain.common.ids import new_id
from skillproof.domain.identity.entities import Role

logger = structlog.get_logger()

MB = 1024 * 1024
AGENT_URL_TTL = timedelta(hours=1)
ORPHAN_AGE = timedelta(hours=24)
DOCUMENT_TYPES = [sniff.PDF, sniff.DOCX, sniff.TXT]
UPLOAD_ROLE = {
    FileKind.METHODOLOGY: Role.TEACHER,
    FileKind.TEMPLATE: Role.TEACHER,
    FileKind.SUBMISSION: Role.STUDENT,
    FileKind.PROJECT_ARCHIVE: Role.STUDENT,
}
ARCHIVE_KINDS = {FileKind.PROJECT_ARCHIVE, FileKind.TEMPLATE}


def archive_limits(settings: Settings) -> ArchiveLimits:
    return ArchiveLimits(
        max_files=settings.max_archive_files,
        max_unpacked_bytes=settings.max_archive_unpacked_mb * MB,
        max_ratio=settings.max_archive_ratio,
    )


def bucket_for(kind: FileKind, settings: Settings) -> str:
    if kind is FileKind.METHODOLOGY:
        return settings.s3_bucket_methodology
    if kind is FileKind.PIPELINE_LOG:
        return settings.s3_bucket_logs
    return settings.s3_bucket_submissions


def safe_filename(name: str) -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1].strip() or "file"
    return re.sub(r"[^\w.\-() ]+", "_", base)[:200]


class FileService:
    def __init__(
        self,
        uow: UnitOfWork,
        storage: FileStorage,
        agents: AgentClient,
        access: FileAccessQueries,
        tasks: TaskQueue,
        clock: Clock,
        settings: Settings,
    ) -> None:
        self._uow = uow
        self._storage = storage
        self._agents = agents
        self._access = access
        self._tasks = tasks
        self._clock = clock
        self._settings = settings

    def limits(self) -> list[FileLimit]:
        documents = [ext for t in DOCUMENT_TYPES for ext in sniff.EXTENSIONS[t]]
        upload_max = self._settings.max_upload_mb * MB
        return [
            FileLimit(FileKind.METHODOLOGY, list(DOCUMENT_TYPES), documents, upload_max),
            FileLimit(FileKind.SUBMISSION, list(DOCUMENT_TYPES), documents, upload_max),
            FileLimit(FileKind.PROJECT_ARCHIVE, [sniff.ZIP], [".zip"], upload_max),
            FileLimit(FileKind.TEMPLATE, [sniff.ZIP], [".zip"], upload_max),
            FileLimit(FileKind.SUBMISSION_ARCHIVE, [sniff.ZIP], [".zip"], self._settings.max_repo_archive_mb * MB),
        ]

    def max_size(self, kind: FileKind) -> int:
        for limit in self.limits():
            if limit.kind is kind:
                return limit.max_size_bytes
        return self._settings.max_upload_mb * MB

    async def upload(
        self, actor: AccessClaims, kind: FileKind, filename: str, declared_type: str, data: bytes
    ) -> UploadedFileDTO:
        required_role = UPLOAD_ROLE.get(kind)
        if required_role is None:
            raise ValidationError(
                "file.kind.not_allowed", "Этот тип файла загружает только сервер", {"kind": "not_allowed"}
            )
        if actor.role is not required_role:
            raise AccessDeniedError("file.kind.forbidden", "Этот тип файла вам загружать нельзя")
        if len(data) > self.max_size(kind):
            raise PayloadTooLargeError("file.too_large", f"Файл больше {self._settings.max_upload_mb} МБ")
        if not data:
            raise ValidationError("file.empty", "Файл пуст", {"file": "empty"})
        name = safe_filename(filename)
        del declared_type  # the client-declared type is not trusted
        if kind in ARCHIVE_KINDS:
            if not data.startswith(b"PK\x03\x04") or sniff.extension_of(name) != ".zip":
                raise UnsupportedMediaTypeError("file.unsupported_type", "Нужен архив ZIP")
            # Structure, paths and sizes are checked before the archive is stored (and again before unpacking).
            inspect_archive(data, archive_limits(self._settings))
            content_type = sniff.ZIP
        else:
            detected = sniff.detect_document_type(data)
            if detected is None or sniff.extension_of(name) not in sniff.EXTENSIONS[detected]:
                raise UnsupportedMediaTypeError("file.unsupported_type", "Допустимы PDF, DOCX и TXT")
            content_type = detected

        stored = StoredFile(
            id=new_id(),
            bucket=bucket_for(kind, self._settings),
            object_key="",
            original_name=name,
            content_type=content_type,
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            kind=kind,
            uploaded_by=actor.user_id,
        )
        stored.object_key = f"{kind.value}/{stored.id}{sniff.extension_of(name)}"
        await self._storage.put(stored.bucket, stored.object_key, data, content_type)
        if kind not in ARCHIVE_KINDS:
            stored.page_count = await self._inspect_pages(stored)
        self._uow.files.add(stored)
        await self._uow.commit()
        if stored.page_count is None and kind not in ARCHIVE_KINDS:
            await self._tasks.enqueue(INSPECT_FILE, file_id=str(stored.id))
        logger.info("file_uploaded", file_id=str(stored.id), kind=kind.value, size_bytes=stored.size_bytes)
        return UploadedFileDTO(
            id=stored.id,
            kind=kind,
            original_name=stored.original_name,
            content_type=content_type,
            size_bytes=stored.size_bytes,
            page_count=stored.page_count,
        )

    async def download(self, actor: AccessClaims, file_id: uuid.UUID) -> tuple[StoredFile, bytes]:
        """Access check + content. Files are streamed through the API (same origin as the UI): the storage is
        never published, so downloads also work from a phone in the local network."""
        stored = await self._uow.files.get(file_id)
        if stored is None:
            raise NotFoundError("file.not_found", "Файл не найден")
        if not await self._access.can_download(file_id, actor.user_id):
            raise AccessDeniedError("file.forbidden", "Нет доступа к файлу")
        return stored, await self._storage.get(stored.bucket, stored.object_key)

    async def agent_link(self, stored: StoredFile) -> FileLink:
        url = await self._storage.presigned_url(stored.bucket, stored.object_key, AGENT_URL_TTL, public=False)
        return FileLink(
            url=url, sha256=stored.sha256, content_type=stored.content_type, original_name=stored.original_name
        )

    async def inspect_file(self, file_id: uuid.UUID) -> None:
        stored = await self._uow.files.get(file_id)
        if stored is None or stored.page_count is not None:
            return
        link = await self.agent_link(stored)
        inspection = await self._agents.inspect_document(link)
        stored.page_count = inspection.page_count
        await self._uow.commit()
        logger.info("file_inspected", file_id=str(file_id), page_count=inspection.page_count)

    async def reap_orphans(self) -> int:
        orphans = await self._uow.files.list_orphans(self._clock.now() - ORPHAN_AGE, limit=500)
        for stored in orphans:
            await self._storage.delete(stored.bucket, stored.object_key)
            await self._uow.files.delete(stored)
        await self._uow.commit()
        if orphans:
            logger.info("orphan_files_reaped", count=len(orphans))
        return len(orphans)

    async def _inspect_pages(self, stored: StoredFile) -> int | None:
        try:
            link = await self.agent_link(stored)
            inspection = await asyncio.wait_for(
                self._agents.inspect_document(link), timeout=self._settings.agent_inspect_timeout_s
            )
        except Exception as exc:  # noqa: BLE001 - page count is optional, the task fills it later
            logger.info("file_inspect_deferred", file_id=str(stored.id), error_type=type(exc).__name__)
            return None
        return inspection.page_count
