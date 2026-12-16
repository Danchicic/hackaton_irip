"""Download pinned files into the Hugging Face cache (``HF_HOME``) and verify their sha256."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from skillproof_detector.errors import ModelCheckError
from skillproof_detector.logs import log
from skillproof_detector.pinned import PinnedModel


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(4 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def mismatched_files(directory: Path, pinned: PinnedModel) -> list[str]:
    """Names of pinned files that are missing or whose sha256 differs."""
    bad = []
    for name, expected in pinned.files.items():
        file = directory / name
        if not file.is_file() or sha256_file(file) != expected:
            bad.append(name)
    return bad


def _snapshot(pinned: PinnedModel, token: str | None, *, local_only: bool, force: bool = False) -> Path:
    from huggingface_hub import snapshot_download

    return Path(
        snapshot_download(
            pinned.model_id,
            revision=pinned.revision,
            allow_patterns=pinned.allow_patterns,
            token=token or None,
            local_files_only=local_only,
            force_download=force,
        )
    )


def _drop_cached(directory: Path, names: list[str]) -> None:
    for name in names:
        link = directory / name
        if link.is_symlink():
            target = link.resolve()
            link.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
        else:
            link.unlink(missing_ok=True)


def ensure_weights(pinned: PinnedModel, token: str | None) -> Path:
    """Return the verified snapshot directory, downloading only what the cache lacks."""
    started = time.monotonic()
    try:
        directory = _snapshot(pinned, token, local_only=True)
        if not mismatched_files(directory, pinned):
            log("weights.cache_hit", model=pinned.kind, duration_s=round(time.monotonic() - started, 2))
            return directory
    except Exception:  # noqa: BLE001 - any cache miss falls through to the download
        pass

    log("weights.download_started", model=pinned.kind, files=len(pinned.files))
    directory = _snapshot(pinned, token, local_only=False)
    bad = mismatched_files(directory, pinned)
    if bad:
        log("weights.checksum_mismatch", model=pinned.kind, files=bad)
        _drop_cached(directory, bad)
        directory = _snapshot(pinned, token, local_only=False, force=True)
        bad = mismatched_files(directory, pinned)
        if bad:
            raise ModelCheckError(f"sha256 mismatch after re-download: {', '.join(sorted(bad))}")
    log("weights.ready", model=pinned.kind, duration_s=round(time.monotonic() - started, 2))
    return directory
