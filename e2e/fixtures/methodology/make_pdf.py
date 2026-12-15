"""Build users_api_metodichka.pdf: a synthetic methodology with exactly three HTTP requirements.

Run with the agents venv (it has fpdf2):  agents/.venv/bin/python e2e/fixtures/methodology/make_pdf.py
Password handling is intentionally absent: in story 1 that rule must come only from the discipline settings.
"""

from pathlib import Path

from fpdf import FPDF

HERE = Path(__file__).parent
FONT_CANDIDATES = [
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]

TEXT = [
    ("h", "Лабораторная работа 3. REST API пользователей"),
    ("h2", "1. Цель работы"),
    ("p", "Разработать REST API для регистрации и просмотра пользователей. Язык и фреймворк выбираются студентом."),
    ("h2", "2. Описание сервиса"),
    ("p", "Сервис хранит пользователей с полями email и password. Регистрация выполняется запросом "
          "POST /register с телом {\"email\": ..., \"password\": ...}. Список пользователей отдаёт GET /users."),
    ("h2", "3. Требования"),
    ("p", "3.1. Регистрация пользователя с новым email возвращает HTTP 201."),
    ("p", "3.2. Повторная регистрация с тем же email возвращает HTTP 409."),
    ("p", "3.3. Запрос списка пользователей GET /users без авторизации возвращает HTTP 401."),
]


def main() -> None:
    font = next(p for p in FONT_CANDIDATES if p.exists())
    pdf = FPDF()
    pdf.add_page()
    pdf.add_font("body", "", str(font))
    pdf.set_auto_page_break(True, margin=15)
    for kind, text in TEXT:
        size = {"h": 16, "h2": 13, "p": 11}[kind]
        pdf.set_font("body", size=size)
        pdf.multi_cell(0, size * 0.6, text)
        pdf.ln(3)
    out = HERE / "users_api_metodichka.pdf"
    pdf.output(str(out))
    print(out)


if __name__ == "__main__":
    main()
