"""Build books_api_zadanie.docx: a synthetic lab assignment "CRUD API for a book catalogue" (FastAPI + PostgreSQL).

Run with the agents venv (it has python-docx):  agents/.venv/bin/python e2e/fixtures/methodology/make_books_api_docx.py
The reference solution lives in e2e/fixtures/apps/books-api-crud. Zip entries get a fixed timestamp,
so a rebuild gives the same bytes. All texts are synthetic.
"""

import io
import zipfile
from datetime import datetime
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).parent
OUT = HERE / "books_api_zadanie.docx"
EPOCH = (2026, 12, 1, 12, 0, 0)
FONT = "Arial"
MONO = "Courier New"


def _style_fonts(document: Document) -> None:
    normal = document.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(11)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.space_after = Pt(6)
    for name, size in (("Title", 20), ("Heading 1", 14), ("Heading 2", 12)):
        style = document.styles[name]
        style.font.name = FONT
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(0x1F, 0x2A, 0x44)
        rpr = style.element.get_or_add_rPr()
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.append(fonts)
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            fonts.set(qn(attr), FONT)
        for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            fonts.attrib.pop(qn(attr), None)
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.keep_with_next = True


def _shade(cell, fill: str) -> None:
    props = cell._tc.get_or_add_tcPr()
    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), fill)
    props.append(shading)


def p(document: Document, text: str, bold_prefix: str | None = None) -> None:
    paragraph = document.add_paragraph()
    if bold_prefix:
        paragraph.add_run(bold_prefix).bold = True
    paragraph.add_run(text)


def bullets(document: Document, items: list[str], style: str = "List Bullet") -> None:
    for item in items:
        document.add_paragraph(item, style=style)


def code(document: Document, lines: list[str]) -> None:
    for index, line in enumerate(lines):
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(0) if index < len(lines) - 1 else Pt(8)
        paragraph.paragraph_format.left_indent = Cm(0.6)
        run = paragraph.add_run(line)
        run.font.name = MONO
        run.font.size = Pt(9.5)
        run._element.rPr.rFonts.set(qn("w:eastAsia"), MONO)


def table(document: Document, header: list[str], rows: list[list[str]], widths: list[float]) -> None:
    tbl = document.add_table(rows=1, cols=len(header))
    tbl.style = "Table Grid"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for cell, text, width in zip(tbl.rows[0].cells, header, widths, strict=True):
        cell.width = Cm(width)
        cell.text = ""
        run = cell.paragraphs[0].add_run(text)
        run.bold = True
        _shade(cell, "DCE3EE")
    for row in rows:
        cells = tbl.add_row().cells
        for cell, text, width in zip(cells, row, widths, strict=True):
            cell.width = Cm(width)
            cell.text = text
    for row in tbl.rows:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.space_after = Pt(2)
                for run in paragraph.runs:
                    run.font.size = Pt(10)
    document.add_paragraph()


def build() -> Document:
    document = Document()
    _style_fonts(document)
    section = document.sections[0]
    section.page_height, section.page_width = Cm(29.7), Cm(21.0)
    section.left_margin = section.right_margin = Cm(2.0)
    section.top_margin = section.bottom_margin = Cm(2.0)
    created = datetime(*EPOCH)
    document.core_properties.author = "SkillProof synthetic"
    document.core_properties.title = "ЛР 4. CRUD API каталога книг"
    document.core_properties.created = created
    document.core_properties.modified = created

    sub = document.add_paragraph("Дисциплина «Разработка веб-API» · группа ПИ-31")
    sub.alignment = WD_ALIGN_PARAGRAPH.LEFT
    sub.runs[0].font.color.rgb = RGBColor(0x5A, 0x66, 0x7A)
    document.add_heading("Лабораторная работа 4. CRUD API каталога книг на FastAPI", level=0)

    document.add_heading("1. Цель работы", level=1)
    p(document, "Научиться проектировать REST API с хранением данных в реляционной базе, валидацией входных "
                "данных и корректными кодами ответа, а также писать автоматические тесты, которые проверяют "
                "запущенный сервис через HTTP.")

    document.add_heading("2. Что нужно сделать", level=1)
    bullets(document, [
        "Реализовать сервис «Каталог книг» на FastAPI с полным набором операций CRUD.",
        "Хранить данные в PostgreSQL. Сервис и база запускаются одной командой docker compose up -d --build.",
        "Написать автотесты на pytest, которые обращаются к работающему API по HTTP и используют "
        "подготовленные тестовые данные.",
        "Описать запуск сервиса и тестов в README.md.",
    ])

    document.add_heading("3. Технологии", level=1)
    table(document, ["Компонент", "Требование"], [
        ["Язык", "Python 3.12"],
        ["Веб-фреймворк", "FastAPI, схемы запросов и ответов на Pydantic v2"],
        ["База данных", "PostgreSQL 16 (образ postgres:16-alpine)"],
        ["Доступ к БД", "SQLAlchemy 2.x (ORM или Core). Таблицы создаются при старте сервиса или миграцией Alembic"],
        ["Тесты", "pytest и httpx. Тесты ходят в API по HTTP, TestClient и прямой доступ к базе не используются"],
        ["Запуск", "Docker и Docker Compose"],
    ], [4.5, 12.5])

    document.add_heading("4. Модель данных «Книга»", level=1)
    table(document, ["Поле", "Тип", "Правила"], [
        ["id", "integer", "Первичный ключ, назначает сервер. В запросах не передаётся"],
        ["title", "string", "Обязательное, от 1 до 200 символов после удаления пробелов по краям"],
        ["author", "string", "Обязательное, от 1 до 120 символов после удаления пробелов по краям"],
        ["year", "integer", "Обязательное, от 1450 до текущего года включительно"],
        ["isbn", "string", "Обязательное, ровно 13 цифр, уникально в каталоге"],
        ["pages", "integer | null", "Необязательное, больше 0"],
        ["available", "boolean", "Необязательное, по умолчанию true"],
        ["created_at", "datetime", "Время создания записи (UTC, ISO 8601, допускаются доли секунды), назначает сервер"],
    ], [3.0, 3.0, 11.0])

    document.add_heading("5. Эндпоинты", level=1)
    p(document, "Все тела запросов и ответов — JSON. Сервис слушает порт 8000.")
    table(document, ["Метод и путь", "Назначение", "Успех", "Ошибки"], [
        ["GET /health", "Проверка работоспособности, ответ {\"status\": \"ok\"}", "200", "—"],
        ["POST /books", "Создать книгу, вернуть созданную запись", "201", "409, 422"],
        ["GET /books", "Список книг с фильтрами и пагинацией", "200", "422"],
        ["GET /books/{id}", "Получить книгу по id", "200", "404"],
        ["PUT /books/{id}", "Полностью заменить книгу: тело как у POST, пропущенные pages и available "
         "получают значения по умолчанию", "200",
         "404, 409, 422"],
        ["PATCH /books/{id}", "Частично изменить книгу: передаются только меняемые поля", "200", "404, 409, 422"],
        ["DELETE /books/{id}", "Удалить книгу, тело ответа пустое", "204", "404"],
    ], [3.6, 8.4, 1.6, 3.4])

    document.add_heading("5.1. Параметры списка GET /books", level=2)
    bullets(document, [
        "author — подстрока имени автора без учёта регистра (например, author=тол находит «Лев Толстой»);",
        "available — true или false;",
        "limit — от 1 до 100, по умолчанию 20;",
        "offset — от 0, по умолчанию 0.",
    ])
    p(document, "Книги возвращаются отсортированными по id по возрастанию. Ответ — объект "
                "{\"items\": [...], \"total\": N}, где total — число книг с учётом фильтров, но без учёта "
                "limit и offset.")

    document.add_heading("5.2. Ошибки", level=2)
    bullets(document, [
        "404 — книги с таким id нет, в том числе для id вне диапазона целых чисел базы. "
        "Тело: {\"detail\": \"Book not found\"}.",
        "409 — книга с таким isbn уже есть (при создании и при изменении). "
        "Тело: {\"detail\": \"Book with this ISBN already exists\"}.",
        "422 — тело или параметры не прошли валидацию (стандартный ответ FastAPI).",
        "503 — база данных недоступна. Тело: {\"detail\": \"Database unavailable\"}. "
        "GET /health в этом случае тоже отвечает 503.",
        "Сервис не отдаёт трассировки стека и текст ошибок базы данных в ответах.",
    ])

    document.add_heading("5.3. Пример", level=2)
    code(document, [
        "POST /books",
        '{"title": "Тихий берег", "author": "Анна Северова", "year": 2019,',
        ' "isbn": "9785000000011", "pages": 312}',
        "",
        "HTTP/1.1 201 Created",
        '{"id": 1, "title": "Тихий берег", "author": "Анна Северова", "year": 2019,',
        ' "isbn": "9785000000011", "pages": 312, "available": true,',
        ' "created_at": "2026-12-01T12:00:00Z"}',
    ])

    document.add_heading("6. Запуск", level=1)
    bullets(document, [
        "docker-compose.yml в корне проекта содержит сервисы db (PostgreSQL) и api (сервис на порту 8000).",
        "Параметры подключения к базе передаются через переменные окружения (например, DATABASE_URL), "
        "а не зашиваются в код.",
        "api стартует только после готовности базы (healthcheck у db и depends_on с condition: service_healthy).",
        "После docker compose up -d --build запрос GET http://localhost:8000/health возвращает 200 "
        "без дополнительных ручных действий.",
    ])

    document.add_heading("7. Автотесты", level=1)
    p(document, "Тесты проверяют уже запущенный сервис как чёрный ящик, обращаясь к нему по HTTP.")
    bullets(document, [
        "Тесты лежат в папке tests/, запускаются командой pytest.",
        "Адрес API берётся из переменной окружения BASE_URL, по умолчанию http://localhost:8000.",
        "Тестовые данные лежат в файле tests/data/books.json: не меньше 5 книг с разными авторами, годами "
        "и значениями available. Данные выдуманные.",
        "Тесты подключают данные через фикстуры pytest. Каждый тест независим от порядка запуска и "
        "удаляет созданные им записи. Повторный запуск тестов на той же базе проходит без ошибок.",
        "Чтобы повторные запуски не конфликтовали по isbn, тесты делают isbn уникальным для запуска "
        "(например, заменяют последние цифры).",
        "В docker-compose.yml есть сервис tests (профиль test), который запускает pytest против api: "
        "docker compose --profile test run --rm tests.",
    ])
    document.add_heading("7.1. Обязательные проверки (не меньше 12 тестов)", level=2)
    bullets(document, [
        "GET /health возвращает 200.",
        "Создание книги: 201, ответ содержит id, created_at и переданные поля; available по умолчанию true.",
        "Валидация при создании: пустой title, year вне диапазона, isbn не из 13 цифр, pages = 0 — "
        "каждый случай даёт 422 (параметризованный тест).",
        "Повторный isbn при создании — 409.",
        "Получение по id — 200; несуществующий id — 404.",
        "Список: созданные из books.json книги присутствуют в ответе (при необходимости тест проходит все "
        "страницы), total не меньше их количества.",
        "Фильтр по author (без учёта регистра) и по available.",
        "Пагинация: limit и offset возвращают нужный срез, limit = 0 и limit = 101 — 422.",
        "PUT заменяет все поля; PUT без обязательного поля — 422; PUT несуществующей книги — 404.",
        "PATCH меняет только переданные поля; PATCH с isbn другой книги — 409.",
        "DELETE возвращает 204, после чего GET той же книги — 404; повторный DELETE — 404.",
    ], style="List Number")

    document.add_heading("8. Структура проекта (рекомендуемая)", level=1)
    code(document, [
        "books-api/",
        "├── app/            # код сервиса: main.py, models.py, schemas.py, db.py, ...",
        "├── tests/",
        "│   ├── conftest.py",
        "│   ├── data/books.json",
        "│   └── test_books.py",
        "├── Dockerfile",
        "├── docker-compose.yml",
        "├── requirements.txt",
        "└── README.md",
    ])

    document.add_heading("9. Сдача работы", level=1)
    p(document, "Работа сдаётся ZIP-архивом проекта или ссылкой на публичный репозиторий GitHub. В архив не "
                "кладутся виртуальное окружение, кэши и файлы .env с реальными секретами. README.md содержит "
                "команды запуска сервиса и тестов и пример запроса.")

    document.add_heading("10. Критерии оценки", level=1)
    table(document, ["Критерий", "Баллы"], [
        ["Сервис и база поднимаются одной командой, /health отвечает 200", "15"],
        ["Все операции CRUD работают и возвращают коды из раздела 5", "25"],
        ["Валидация полей, уникальность isbn, формат ошибок", "15"],
        ["Фильтры и пагинация списка", "10"],
        ["Автотесты: покрыты проверки из 7.1, данные из books.json, тесты проходят повторно", "25"],
        ["README, структура кода, отсутствие секретов в коде", "10"],
        ["Итого", "100"],
    ], [14.0, 3.0])

    document.add_heading("11. Вопросы к защите", level=1)
    bullets(document, [
        "Чем PUT отличается от PATCH и как это видно в вашем коде?",
        "Где проверяется уникальность isbn и что произойдёт при двух одновременных запросах с одним isbn?",
        "Почему тесты обращаются к API по HTTP, а не к функциям напрямую? Какие у этого плюсы и минусы?",
        "Как тесты остаются независимыми друг от друга и от данных, которые уже есть в базе?",
        "Что вернёт сервис, если база недоступна, и что увидит пользователь?",
    ], style="List Number")
    return document


def _normalize_zip(data: bytes) -> bytes:
    src = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            if info.filename.endswith("/"):
                continue
            dst.writestr(zipfile.ZipInfo(info.filename, EPOCH), src.read(info.filename), zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def main() -> None:
    buf = io.BytesIO()
    build().save(buf)
    OUT.write_bytes(_normalize_zip(buf.getvalue()))
    print(f"{OUT.name} {OUT.stat().st_size}")  # noqa: T201


if __name__ == "__main__":
    main()
