import io
import stat
import zipfile

import pytest

from skillproof.application.files.archive import ArchiveLimits, inspect_archive, normalize_archive
from skillproof.domain.common.errors import ValidationError

LIMITS = ArchiveLimits(max_files=10, max_unpacked_bytes=10_000, max_ratio=50)


def make_zip(entries: dict[str, bytes], *, symlink: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "/etc/passwd")
    return buf.getvalue()


def code_of(data: bytes) -> str:
    with pytest.raises(ValidationError) as exc:
        inspect_archive(data, LIMITS)
    return exc.value.code


def test_valid_archive_strips_wrapping_folder_and_junk() -> None:
    data = make_zip(
        {"project/app/main.py": b"print(1)\n", "project/README.md": b"# x\n", "__MACOSX/project/._README.md": b"x"}
    )
    normalized, summary = normalize_archive(data, LIMITS)
    assert summary.root_prefix == "project/"
    assert sorted(summary.files) == ["README.md", "app/main.py"]
    with zipfile.ZipFile(io.BytesIO(normalized)) as zf:
        assert sorted(zf.namelist()) == ["README.md", "app/main.py"]
        assert zf.read("app/main.py") == b"print(1)\n"


def test_flat_archive_keeps_paths() -> None:
    summary = inspect_archive(make_zip({"main.py": b"x", "app/a.py": b"y"}), LIMITS)
    assert summary.root_prefix == ""
    assert sorted(summary.files) == ["app/a.py", "main.py"]


@pytest.mark.parametrize("name", ["../evil.py", "app/../../evil.py", "/etc/passwd", "C:/x.py"])
def test_paths_outside_workdir_are_rejected(name: str) -> None:
    assert code_of(make_zip({name: b"x"})) == "file.archive.bad_path"


def test_symlink_is_rejected() -> None:
    assert code_of(make_zip({"a.py": b"x"}, symlink="link")) == "file.archive.symlink"


def test_too_many_files() -> None:
    assert code_of(make_zip({f"f{i}.txt": b"x" for i in range(11)})) == "file.archive.too_many_files"


def test_unpacked_size_limit() -> None:
    assert code_of(make_zip({"big.bin": bytes(range(256)) * 50})) == "file.archive.too_large_unpacked"


def test_zip_bomb_ratio() -> None:
    assert code_of(make_zip({"zeros.txt": b"0" * 9_000})) == "file.archive.suspicious_ratio"


def test_corrupted_archive() -> None:
    data = bytearray(make_zip({"a.py": b"print('hello world')\n" * 20}))
    data[60] ^= 0xFF  # damage compressed bytes: CRC check fails
    assert code_of(bytes(data)) in {"file.archive.corrupted"}
    assert code_of(b"PK\x03\x04 not a zip") == "file.archive.corrupted"


def test_empty_archive() -> None:
    assert code_of(make_zip({"__MACOSX/x": b"x"})) == "file.archive.empty"
