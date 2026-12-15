"""Synthetic methodologies for the long-term memory scenario (docs/specs/skillproof-long-term-memory.md).

A — registration, B — booking, C — course enrollment. None of them says to compare a list or an owner before
and after a refused operation: in C that check may come only from the teacher's profile.
Run with the agents venv (it has fpdf2):  agents/.venv/bin/python e2e/fixtures/methodology/make_memory_pdfs.py
"""

from pathlib import Path

from fpdf import FPDF

HERE = Path(__file__).parent
FONT_CANDIDATES = [
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]

DOCS: dict[str, list[tuple[str, str]]] = {
    "memory_a_registration.pdf": [
        ("h", "Лабораторная работа 1. Регистрация пользователей"),
        ("h2", "1. Цель работы"),
        ("p", "Разработать HTTP-сервис регистрации пользователей. Язык и фреймворк выбираются студентом."),
        ("h2", "2. Описание сервиса"),
        ("p", "Регистрация выполняется запросом POST /register с телом {\"email\": ..., \"password\": ...}. "
              "Список зарегистрированных пользователей отдаёт GET /users."),
        ("h2", "3. Требования"),
        ("p", "3.1. Регистрация с новым email возвращает HTTP 201."),
        ("p", "3.2. Повторная регистрация с тем же email отклоняется с HTTP 409."),
        ("p", "3.3. GET /users возвращает список email зарегистрированных пользователей."),
    ],
    "memory_b_booking.pdf": [
        ("h", "Лабораторная работа 2. Бронирование мест"),
        ("h2", "1. Цель работы"),
        ("p", "Разработать HTTP-сервис бронирования мест в читальном зале."),
        ("h2", "2. Описание сервиса"),
        ("p", "Бронь создаётся запросом POST /bookings с телом {\"seat\": ..., \"client\": ...}. "
              "Состояние места отдаёт GET /seats/{seat}: свободно оно или кем занято."),
        ("h2", "3. Требования"),
        ("p", "3.1. Бронирование свободного места возвращает HTTP 201."),
        ("p", "3.2. Попытка забронировать уже занятое место отклоняется с HTTP 409."),
        ("p", "3.3. GET /seats/{seat} показывает клиента, за которым закреплено место."),
    ],
    "memory_c_courses.pdf": [
        ("h", "Практическая работа 4. Запись на курсы"),
        ("h2", "1. Цель работы"),
        ("p", "Разработать HTTP-сервис записи студентов на факультативные курсы с ограниченным числом мест."),
        ("h2", "2. Описание сервиса"),
        ("p", "Запись выполняется запросом POST /courses/{id}/enroll с телом {\"student\": ...}. "
              "Список участников курса отдаёт GET /courses/{id}/participants. У курса есть лимит мест."),
        ("h2", "3. Требования"),
        ("p", "3.1. Запись на курс со свободными местами возвращает HTTP 201."),
        ("p", "3.2. Запись на заполненный курс отклоняется с HTTP 409."),
        ("p", "3.3. GET /courses/{id}/participants возвращает список участников курса."),
    ],
}


def main() -> None:
    font = next(p for p in FONT_CANDIDATES if p.exists())
    for name, text in DOCS.items():
        pdf = FPDF()
        pdf.add_page()
        pdf.add_font("body", "", str(font))
        pdf.set_auto_page_break(True, margin=15)
        for kind, line in text:
            size = {"h": 16, "h2": 13, "p": 11}[kind]
            pdf.set_font("body", size=size)
            pdf.multi_cell(0, size * 0.6, line)
            pdf.ln(3)
        out = HERE / name
        pdf.output(str(out))
        print(out)


if __name__ == "__main__":
    main()
