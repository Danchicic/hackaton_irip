"""Synthetic files for the demo: a minimal multi-page PDF and a zip with sample code."""

import io
import zipfile


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(title: str, pages: int) -> bytes:
    """Valid PDF 1.4 with ``pages`` pages of ASCII text (Helvetica)."""
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",  # pages tree, filled below
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    kids: list[int] = []
    for number in range(1, pages + 1):
        lines = [f"{title}", f"Page {number} of {pages}", "SkillProof demo document. Synthetic content."]
        stream = "BT /F1 14 Tf 60 780 Td 18 TL " + " ".join(f"({_escape(line)}) Tj T*" for line in lines) + " ET"
        data = stream.encode("latin-1", errors="replace")
        objects.append(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
        content_id = len(objects)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % content_id
        )
        kids.append(len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % k for k in kids),
        len(kids),
    )
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % index + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


SAMPLE_FILES = {
    "README.md": "# Notes API\n\nRun: `docker compose up`.\n",
    "app/main.py": (
        "from fastapi import FastAPI\n\napp = FastAPI()\nnotes: dict[int, dict] = {}\n\n\n"
        "@app.get('/health')\ndef health() -> dict:\n    return {'status': 'ok'}\n"
    ),
    "docker-compose.yml": "services:\n  api:\n    build: .\n    ports: ['8000:8000']\n",
}


def make_repo_zip(owner: str, variant: int) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in SAMPLE_FILES.items():
            zf.writestr(f"notes-api/{name}", text)
        zf.writestr(
            "notes-api/app/notes.py",
            f"# author: {owner}\n\n\ndef create(notes: dict, note: dict) -> int:\n"
            f"    note_id = len(notes) + {variant}\n    notes[note_id] = note\n    return note_id\n",
        )
    return buffer.getvalue()
