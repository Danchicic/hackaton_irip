"""Validation and normalization of uploaded project ZIPs (stories 2-5 of the e2e spec).

Everything is checked from the central directory and CRC before a single byte reaches a sandbox:
size, number of entries, total unpacked size, compression ratio, path traversal, absolute paths,
symlinks and encryption. A wrapping top-level folder (``project/…``) is stripped, so paths seen by the
teacher, the agents and the similarity check are the same as in the sandbox working directory.
"""

import io
import posixpath
import stat
import zipfile
import zlib
from dataclasses import dataclass

from skillproof.domain.common.errors import ValidationError

# Folders that are never part of the work and are dropped when normalizing.
IGNORED_PREFIXES = ("__MACOSX/",)
IGNORED_NAMES = {".DS_Store", "Thumbs.db"}


@dataclass(frozen=True, slots=True)
class ArchiveLimits:
    max_files: int
    max_unpacked_bytes: int
    max_ratio: int


@dataclass(frozen=True, slots=True)
class ArchiveSummary:
    files: list[str]  # normalized paths, root folder stripped
    unpacked_bytes: int
    root_prefix: str  # stripped wrapping folder with a trailing slash, or ""


def _reject(code: str, detail: str) -> ValidationError:
    return ValidationError(f"file.archive.{code}", detail, {"file": code})


def _is_ignored(name: str) -> bool:
    return name.startswith(IGNORED_PREFIXES) or posixpath.basename(name.rstrip("/")) in IGNORED_NAMES


def _check_name(name: str) -> None:
    if not name or "\x00" in name or "\\" in name:
        raise _reject("bad_path", f"Недопустимое имя файла в архиве: {name[:100]!r}")
    if name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        raise _reject("bad_path", f"Абсолютный путь в архиве: {name[:100]}")
    parts = [p for p in name.split("/") if p]
    if any(p == ".." for p in parts):
        raise _reject("bad_path", f"Путь выходит за пределы каталога работы: {name[:100]}")


def inspect_archive(data: bytes, limits: ArchiveLimits) -> ArchiveSummary:
    """Validate a project ZIP; raise ``ValidationError`` with a ``file.archive.*`` code on any problem."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise _reject("corrupted", "Архив повреждён или это не ZIP") from exc
    with archive:
        infos = archive.infolist()
        if len(infos) > limits.max_files:
            raise _reject("too_many_files", f"В архиве больше {limits.max_files} файлов")
        total = 0
        names: list[str] = []
        for info in infos:
            _check_name(info.filename)
            if info.flag_bits & 0x1:
                raise _reject("encrypted", "Архив защищён паролем")
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise _reject("symlink", f"Символические ссылки в архиве не допускаются: {info.filename[:100]}")
            if info.is_dir() or _is_ignored(info.filename):
                continue
            total += info.file_size
            if total > limits.max_unpacked_bytes:
                raise _reject("too_large_unpacked", "Распакованный архив слишком большой")
            if info.compress_size and info.file_size / info.compress_size > limits.max_ratio:
                raise _reject("suspicious_ratio", f"Подозрительно высокая степень сжатия: {info.filename[:100]}")
            names.append(info.filename)
        if not names:
            raise _reject("empty", "В архиве нет файлов")
        try:
            broken = archive.testzip()
        except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError, OSError) as exc:
            raise _reject("corrupted", "Архив повреждён") from exc
        if broken is not None:
            raise _reject("corrupted", f"Повреждён файл в архиве: {broken[:100]}")
    prefix = _root_prefix(names)
    return ArchiveSummary(files=[n[len(prefix) :] for n in names], unpacked_bytes=total, root_prefix=prefix)


def _root_prefix(names: list[str]) -> str:
    first = {n.split("/", 1)[0] for n in names}
    if len(first) == 1 and all("/" in n for n in names):
        return next(iter(first)) + "/"
    return ""


def normalize_archive(data: bytes, limits: ArchiveLimits) -> tuple[bytes, ArchiveSummary]:
    """Re-pack a validated ZIP without the wrapping folder and junk entries (deterministic order)."""
    summary = inspect_archive(data, limits)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in sorted(src.infolist(), key=lambda i: i.filename):
            if info.is_dir() or _is_ignored(info.filename):
                continue
            name = info.filename[len(summary.root_prefix) :]
            entry = zipfile.ZipInfo(name, date_time=info.date_time)
            perm = (info.external_attr >> 16) & 0o777 or 0o644
            entry.external_attr = (stat.S_IFREG | perm) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(entry, src.read(info))
    return out.getvalue(), summary
