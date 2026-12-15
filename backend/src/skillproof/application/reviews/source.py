"""Source code of a checked attempt for the teacher (stories 4 and 5: jump from evidence to the code).

Files are read from the attempt's stored snapshot (``archive_file_id``: git archive of the checked commit or
the normalized ZIP), so the teacher sees exactly the version that was deployed and reviewed, even after the
sandbox is gone.
"""

import io
import uuid
import zipfile
from dataclasses import dataclass

from skillproof.application.interfaces.storage import FileStorage
from skillproof.application.interfaces.uow import UnitOfWork
from skillproof.application.submissions.common import load_teacher_submission
from skillproof.domain.common.errors import NotFoundError

MAX_FILES = 5000
MAX_FILE_BYTES = 512 * 1024


@dataclass(frozen=True, slots=True)
class SourceVersion:
    attempt_id: uuid.UUID
    attempt_number: int
    version: str  # git commit or ``sha256:<archive>``


@dataclass(frozen=True, slots=True)
class SourceTreeDTO:
    source: SourceVersion
    files: list[str]


@dataclass(frozen=True, slots=True)
class SourceFileDTO:
    source: SourceVersion
    path: str
    content: str
    total_lines: int
    truncated: bool
    binary: bool


def _normalize(path: str) -> str:
    """``./app/x.py``, ``/app/x.py`` and ``app/x.py:12-20`` (an evidence ref) all name ``app/x.py``."""
    path = path.strip()
    if ":" in path:
        head, _, tail = path.rpartition(":")
        if tail.replace("-", "").isdigit():
            path = head
    while path.startswith(("./", "/")):
        path = path.removeprefix("./").removeprefix("/")
    return path


class SubmissionSourceService:
    def __init__(self, uow: UnitOfWork, storage: FileStorage) -> None:
        self._uow = uow
        self._storage = storage

    async def tree(
        self, teacher_id: uuid.UUID, submission_id: uuid.UUID, attempt_id: uuid.UUID | None
    ) -> SourceTreeDTO:
        version, archive = await self._archive(teacher_id, submission_id, attempt_id)
        with archive:
            files = sorted(i.filename for i in archive.infolist() if not i.is_dir())[:MAX_FILES]
        return SourceTreeDTO(source=version, files=files)

    async def file(
        self, teacher_id: uuid.UUID, submission_id: uuid.UUID, path: str, attempt_id: uuid.UUID | None
    ) -> SourceFileDTO:
        version, archive = await self._archive(teacher_id, submission_id, attempt_id)
        wanted = _normalize(path)
        with archive:
            try:
                info = archive.getinfo(wanted)
            except KeyError as exc:
                raise NotFoundError("source.file.not_found", f"Файла {wanted} нет в этой версии") from exc
            with archive.open(info) as fh:
                raw = fh.read(MAX_FILE_BYTES + 1)
        truncated = len(raw) > MAX_FILE_BYTES
        raw = raw[:MAX_FILE_BYTES]
        binary = b"\x00" in raw[:8192]
        content = "" if binary else raw.decode("utf-8", errors="replace")
        return SourceFileDTO(
            source=version,
            path=wanted,
            content=content,
            total_lines=content.count("\n") + (0 if content.endswith("\n") or not content else 1),
            truncated=truncated,
            binary=binary,
        )

    async def _archive(
        self, teacher_id: uuid.UUID, submission_id: uuid.UUID, attempt_id: uuid.UUID | None
    ) -> tuple[SourceVersion, zipfile.ZipFile]:
        submission, _, current = await load_teacher_submission(self._uow, teacher_id, submission_id)
        attempt = current
        if attempt_id is not None and attempt_id != current.id:
            other = await self._uow.attempts.get(attempt_id)
            if other is None or other.submission_id != submission.id:
                raise NotFoundError("attempt.not_found", "Попытка не найдена")
            attempt = other
        stored = await self._uow.files.get(attempt.archive_file_id) if attempt.archive_file_id else None
        if stored is None:
            raise NotFoundError("source.not_available", "Исходники этой попытки ещё не получены")
        data = await self._storage.get(stored.bucket, stored.object_key)
        label = attempt.commit_sha or f"sha256:{stored.sha256}"
        version = SourceVersion(attempt_id=attempt.id, attempt_number=attempt.number, version=label)
        return version, zipfile.ZipFile(io.BytesIO(data))
