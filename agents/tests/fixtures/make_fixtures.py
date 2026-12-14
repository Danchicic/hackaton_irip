"""Regenerates the synthetic PDF fixtures (needs fpdf2 and a TTF font with Cyrillic).

uv run python tests/fixtures/make_fixtures.py [path/to/font.ttf]
"""

import sys
from pathlib import Path

from fpdf import FPDF

HERE = Path(__file__).parent
DEFAULT_FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"

METHODOLOGY = [
    (
        "1. Цель работы",
        [
            "Разработать REST API для регистрации и просмотра пользователей.",
            "Работа выполняется на любом языке программирования.",
        ],
    ),
    (
        "2. Требования к API",
        [
            "Сервис должен возвращать 201 при регистрации, 409 при повторной регистрации "
            "и 401 при запросе списка пользователей без авторизации.",
            "Пароли хранятся только в виде хеша.",
        ],
    ),
    (
        "3. Оформление",
        ["Репозиторий содержит README с инструкцией запуска.", "Сдача выполняется ссылкой на GitHub."],
    ),
]

REPORT = [
    ("1. Введение", ["Отчёт по лабораторной работе 3. Синтетический студент, группа ТЕСТ-01."]),
    (
        "2. Архитектура системы",
        [
            "Приложение состоит из слоя API, сервиса пользователей и хранилища.",
            "Архитектура построена по принципу разделения ответственности.",
        ],
    ),
    ("3. Тестирование", ["Сервис возвращает 201 при регистрации, проверено вручную автором отчёта."]),
    ("4. Заключение", ["Все требования методички выполнены."]),
]


def build(path: Path, sections: list[tuple[str, list[str]]], font: str) -> None:
    pdf = FPDF()
    pdf.add_font("Body", fname=font)
    for title, paragraphs in sections:
        pdf.add_page()
        pdf.set_font("Body", size=16)
        pdf.start_section(title.split(" ", 1)[1])
        pdf.cell(0, 10, title, new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Body", size=11)
        for paragraph in paragraphs:
            pdf.multi_cell(0, 7, paragraph, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(path))


if __name__ == "__main__":
    font = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_FONT
    build(HERE / "lab3_metodichka.pdf", METHODOLOGY, font)
    build(HERE / "otchet_lab3.pdf", REPORT, font)
    print("fixtures written")
