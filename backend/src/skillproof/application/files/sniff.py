"""File type detection by content (section 5.6): the extension alone is not trusted."""

import io
import zipfile

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TXT = "text/plain"
ZIP = "application/zip"
LOG = "text/plain"

EXTENSIONS = {PDF: [".pdf"], DOCX: [".docx"], TXT: [".txt"]}


def detect_document_type(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return PDF
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
        except zipfile.BadZipFile:
            return None
        if "word/document.xml" in names and "[Content_Types].xml" in names:
            return DOCX
        return None
    if _looks_like_text(data):
        return TXT
    return None


def _looks_like_text(data: bytes) -> bool:
    sample = data[:65536]
    if b"\x00" in sample:
        return False
    for encoding in ("utf-8", "cp1251"):
        try:
            sample.decode(encoding)
        except UnicodeDecodeError:
            if encoding == "utf-8" and len(sample) == 65536:
                # A multi-byte character may be cut at the sample boundary.
                try:
                    sample[:-4].decode("utf-8")
                except UnicodeDecodeError:
                    continue
                return True
            continue
        return True
    return False


def extension_of(filename: str) -> str:
    dot = filename.rfind(".")
    return filename[dot:].lower() if dot != -1 else ""
