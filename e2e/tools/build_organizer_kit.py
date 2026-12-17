"""Build organizer-kit/files: every synthetic file the organiser needs to walk the stories in the UI.

Run with the agents venv (fpdf2, python-docx):  agents/.venv/bin/python e2e/tools/build_organizer_kit.py
The output is committed: the organiser downloads it from http://<host>:8080/kit/ or takes it from the folder,
without any developer tools. ZIP entries get a fixed timestamp, so a rebuild gives the same bytes.
All texts are synthetic; no real people, no real coursework.
"""

import io
from datetime import UTC, datetime
import shutil
import zipfile
from pathlib import Path

from docx import Document
from fpdf import FPDF

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "e2e" / "fixtures"
OUT = ROOT / "organizer-kit" / "files"
FONT_CANDIDATES = [
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]
EPOCH = (2026, 12, 1, 12, 0, 0)
FIXED_DATE = datetime(*EPOCH, tzinfo=UTC)

PRACTICE_METHODOLOGY = [
    ("h", "Практическая работа 2. Исследование времени отклика веб-сервиса"),
    ("h2", "1. Цель работы"),
    ("p", "Измерить время отклика учебного веб-сервиса при разной нагрузке и объяснить полученные результаты."),
    ("h2", "2. Порядок выполнения"),
    ("p", "Запустите сервис локально. Выполните серию из ста запросов к одному эндпоинту при одном, пяти и "
          "двадцати параллельных клиентах. Запишите медиану и девяностый перцентиль времени отклика."),
    ("h2", "3. Содержание отчёта"),
    ("p", "Отчёт содержит описание стенда, таблицу измерений, график и выводы. Объём основной части — "
          "не менее двух страниц."),
]

REPORT_OWN = [
    "Отчёт по практической работе 2",
    "Стенд",
    "Сервис запускался на ноутбуке с четырьмя ядрами и восемью гигабайтами памяти. Я поднял его через "
    "docker compose, база данных работала в соседнем контейнере. Перед измерениями прогрел сервис десятью "
    "запросами, потому что первые ответы заметно медленнее: в первый раз ответ пришёл почти через секунду.",
    "Измерения",
    "При одном клиенте медиана получилась 18 мс, девяностый перцентиль — 25 мс. С пятью клиентами медиана выросла "
    "до 31 мс, а с двадцатью — до 140 мс, причём перцентиль подскочил до 410 мс. Несколько раз я повторял серию, "
    "разброс между повторами был около десяти процентов.",
    "Выводы",
    "Пока клиентов мало, время отклика почти не меняется. Когда их становится двадцать, запросы начинают ждать "
    "свободное соединение с базой: в пуле по умолчанию всего десять соединений. Я увеличил пул до двадцати, и "
    "перцентиль снизился до 190 мс. Дальше упираемся в процессор, это видно по загрузке в docker stats.",
]

REPORT_GENERATED = (
    "Введение\n\n"
    "В рамках данной практической работы было проведено всестороннее исследование времени отклика веб-сервиса "
    "при различных уровнях нагрузки. Актуальность исследования обусловлена тем, что производительность "
    "веб-приложений является одним из ключевых факторов, влияющих на качество пользовательского опыта.\n\n"
    "Методология\n\n"
    "Для проведения эксперимента была использована следующая методология. Во-первых, сервис был развернут в "
    "изолированной среде с использованием технологии контейнеризации. Во-вторых, была выполнена серия "
    "нагрузочных тестов с одним, пятью и двадцатью параллельными клиентами. В-третьих, полученные данные были "
    "проанализированы с применением статистических методов, в частности, расчета медианы и перцентилей.\n\n"
    "Результаты\n\n"
    "Полученные результаты демонстрируют, что при увеличении числа параллельных клиентов время отклика "
    "существенно возрастает. Важно отметить, что рост носит нелинейный характер, что свидетельствует о наличии "
    "узкого места в архитектуре системы. Таким образом, можно сделать вывод о том, что ключевым ограничивающим "
    "фактором является пул соединений с базой данных.\n\n"
    "Заключение\n\n"
    "В заключение следует подчеркнуть, что проведенное исследование позволило выявить основные закономерности "
    "изменения времени отклика. Полученные знания могут быть успешно применены при проектировании "
    "высоконагруженных систем. В дальнейшем целесообразно рассмотреть влияние кэширования на производительность.\n"
)

ENGLISH_REPORT = (
    "Practical work 2. Response time study\n\n"
    "The service was started locally with docker compose. We sent one hundred requests with one, five and twenty "
    "parallel clients. The median grew from 18 ms to 140 ms, and the 90th percentile reached 410 ms with twenty "
    "clients. The database connection pool was the bottleneck; raising it to twenty connections helped.\n"
)

CODE_BLOCK = "```python\nimport time\nstart = time.perf_counter()\nresponse = client.get('/users')\nprint(time.perf_counter() - start)\n```"


def _font() -> Path:
    return next(p for p in FONT_CANDIDATES if p.exists())


def pdf(blocks: list[tuple[str, str]]) -> bytes:
    doc = FPDF()
    doc.set_creation_date(FIXED_DATE)
    doc.add_page()
    doc.add_font("body", "", str(_font()))
    doc.set_auto_page_break(True, margin=15)
    for kind, text in blocks:
        size = {"h": 16, "h2": 13, "p": 11, "code": 9}[kind]
        doc.set_font("body", size=size)
        doc.multi_cell(0, size * 0.6, text)
        doc.ln(3)
    return bytes(doc.output())


def scan_pdf() -> bytes:
    """A 'scan': one page with drawn shapes only, no extractable text layer."""
    doc = FPDF()
    doc.set_creation_date(FIXED_DATE)
    doc.add_page()
    doc.set_fill_color(200, 200, 200)
    for row in range(12):
        doc.rect(20, 20 + row * 20, 170, 8, style="F")
    return bytes(doc.output())


def docx(paragraphs: list[str]) -> bytes:
    document = Document()
    document.core_properties.author = "SkillProof synthetic"
    document.core_properties.created = FIXED_DATE.replace(tzinfo=None)
    document.core_properties.modified = FIXED_DATE.replace(tzinfo=None)
    for text in paragraphs:
        document.add_paragraph(text)
    buf = io.BytesIO()
    document.save(buf)
    return _normalize_zip(buf.getvalue())


def _normalize_zip(data: bytes) -> bytes:
    """Rewrite a ZIP container with fixed timestamps (DOCX keeps its entry order)."""
    src = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            dst.writestr(zipfile.ZipInfo(info.filename, EPOCH), src.read(info.filename), zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def zip_dir(directory: Path, root_folder: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(directory.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.name != ".DS_Store":
                info = zipfile.ZipInfo(f"{root_folder}/{path.relative_to(directory).as_posix()}", EPOCH)
                info.external_attr = 0o644 << 16
                zf.writestr(info, path.read_bytes(), zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def long_report() -> list[str]:
    """A long Russian report (well above one ModernBERT window): the detector covers only its head."""
    paragraphs = list(REPORT_OWN)
    for number in range(1, 91):
        paragraphs.append(f"Серия измерений {number}")
        paragraphs.append(
            f"В серии {number} я повторил прогон с тем же числом клиентов, но поменял порядок запросов. "
            f"Медиана держалась около {15 + number % 7} мс при одном клиенте, а при двадцати клиентах колебалась "
            f"между {120 + number % 30} и {160 + number % 25} мс. Заметил, что после перезапуска контейнера "
            "первые две-три секунды ответы медленнее, поэтому такие запросы не учитывал. В журнале сервиса "
            "ошибок не было, а в журнале базы появлялись строки об ожидании свободного соединения."
        )
    return paragraphs


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    files: dict[str, bytes] = {}

    methodology = FIX / "methodology"
    for name in ("users_api_metodichka.pdf", "memory_a_registration.pdf", "memory_b_booking.pdf",
                 "memory_c_courses.pdf", "books_api_zadanie.docx"):
        files[name] = (methodology / name).read_bytes()

    for app in sorted((FIX / "apps").iterdir()):
        if app.is_dir():
            files[f"{app.name}.zip"] = zip_dir(app, app.name)
    for name in ("template", "sub-a", "sub-b", "sub-c"):
        files[f"similarity-{name}.zip"] = zip_dir(FIX / "similarity" / name, "lab1")

    methodology_text = [text for _, text in PRACTICE_METHODOLOGY]
    files["practice2_metodichka.pdf"] = pdf(PRACTICE_METHODOLOGY)
    files["report-own.pdf"] = pdf([("h", REPORT_OWN[0])] + [("p", t) for t in REPORT_OWN[1:]])
    files["report-own.docx"] = docx(REPORT_OWN)
    files["report-own.txt"] = ("\n\n".join(REPORT_OWN) + "\n").encode()
    files["report-generated.txt"] = REPORT_GENERATED.encode()
    files["report-generated.docx"] = docx(REPORT_GENERATED.strip().split("\n\n"))
    files["report-mixed.pdf"] = pdf(
        [("p", t) for t in REPORT_OWN[:5]] + [("p", t) for t in REPORT_GENERATED.strip().split("\n\n")[4:]]
    )
    files["report-long.docx"] = docx(long_report())
    files["report-with-methodology-and-code.txt"] = (
        "\n\n".join(methodology_text + REPORT_OWN[:5] + [CODE_BLOCK] + REPORT_OWN[5:]) + "\n"
    ).encode()
    files["report-only-methodology.txt"] = ("\n\n".join(methodology_text) + "\n").encode()
    files["report-english.txt"] = ENGLISH_REPORT.encode()
    files["report-scan-no-text.pdf"] = scan_pdf()

    for name, data in sorted(files.items()):
        (OUT / name).write_bytes(data)
        print(f"{name:45} {len(data):>8}")  # noqa: T201


if __name__ == "__main__":
    main()
