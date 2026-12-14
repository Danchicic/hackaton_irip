"""Раскладывает бандл макета docs/design/mockup.html на отдельные экраны.

Макет — HTML-бандл: внешний шаблон с 20 iframe и манифест, где каждый экран
лежит вложенным бандлом (gzip + base64). Скрипт достаёт разметку каждого экрана,
убирает встроенные шрифты и пишет docs/design/screens/<slug>.html.

Файлы в screens/ нужны для чтения (структура, тексты, стили, логика состояний
в <script type="text/x-dc">). В браузере они не открываются: рантайм бандла
в них не входит. Для просмотра используйте mockup.html или screenshots/.

Запуск из корня репозитория:  python3 -I docs/design/extract_screens.py
"""

from __future__ import annotations

import base64
import gzip
import json
import re
import sys
from pathlib import Path

DESIGN_DIR = Path(__file__).resolve().parent
MOCKUP = DESIGN_DIR / "mockup.html"
OUT_DIR = DESIGN_DIR / "screens"

# Код экрана из заголовка макета → имя файла.
SLUGS = {
    "0": "00-login",
    "1": "01-teacher-assignments",
    "1а": "01a-teacher-assignments-filters",
    "2": "02-wizard-basics",
    "3": "03-wizard-requirements",
    "3а": "03a-wizard-requirement-add",
    "4": "04-wizard-questions",
    "5": "05-wizard-review-publish",
    "6": "06-assignment-students",
    "6а": "06a-assignment-edit",
    "7": "07-submission-report",
    "С1": "s1-student-subjects",
    "С2": "s2-student-subject",
    "С2а": "s2a-student-subject-file",
    "С3": "s3-student-assignment",
    "С3а": "s3a-student-assignment-file",
    "С4": "s4-student-submit",
    "С4а": "s4a-student-submit-file",
    "С5": "s5-student-submitted",
    "С5а": "s5a-student-submitted-file",
}

FONT_FACE = re.compile(r"(/\*[^*]*\*/\s*)?@font-face\s*\{[^}]*\}\s*", re.S)


def bundler_block(html: str, kind: str) -> str:
    match = re.search(rf'<script type="__bundler/{kind}">(.*?)</script>', html, re.S)
    if match is None:
        raise ValueError(f"block __bundler/{kind} not found")
    return match.group(1)


def decode_asset(asset: dict) -> bytes:
    raw = base64.b64decode(asset["data"])
    return gzip.decompress(raw) if asset.get("compressed") else raw


def main() -> int:
    outer = MOCKUP.read_text(encoding="utf-8")
    manifest = json.loads(bundler_block(outer, "manifest"))
    template = json.loads(bundler_block(outer, "template"))

    boards = re.findall(
        r'<h2>(.*?)</h2><iframe src="about:blank#([0-9a-f-]+)"[^>]*width="(\d+)" height="(\d+)"',
        template,
    )
    OUT_DIR.mkdir(exist_ok=True)
    for title, asset_id, width, height in boards:
        code = title.split(" · ", 1)[0].strip()
        slug = SLUGS.get(code)
        if slug is None:
            print(f"skip: unknown screen code {code!r} ({title})", file=sys.stderr)
            continue
        inner = decode_asset(manifest[asset_id]).decode("utf-8")
        screen = json.loads(bundler_block(inner, "template"))
        screen = FONT_FACE.sub("", screen)
        header = f"<!-- {title} · {width}×{height} · источник: docs/design/mockup.html -->\n"
        (OUT_DIR / f"{slug}.html").write_text(header + screen, encoding="utf-8")
        print(f"{slug}.html  {title}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
