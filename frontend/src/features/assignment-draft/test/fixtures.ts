import type { AssignmentDraft, TeachingLoad } from "../api/draft-api";

/** Синтетические данные для тестов мастера (формы — по OpenAPI). */
export const TEACHING_LOAD: TeachingLoad = {
  semester: null,
  disciplines: [
    {
      id: "d-web",
      name: "Веб-разработка",
      groups: [
        { id: "g-ikbo", name: "ИКБО-01-23", students_count: 24 },
        { id: "g-ikbo2", name: "ИКБО-02-23", students_count: 20 },
      ],
    },
    { id: "d-db", name: "Базы данных", groups: [{ id: "g-uebo", name: "УЭБО-01-23", students_count: 22 }] },
  ],
};

export function makeDraft(overrides: Partial<AssignmentDraft> = {}): AssignmentDraft {
  return {
    assignment_id: "a1",
    version_id: "v1",
    version_number: 1,
    is_published: false,
    title: "Лабораторная №3 · REST API сервиса заметок",
    discipline: { id: "d-web", name: "Веб-разработка" },
    group: { id: "g-ikbo", name: "ИКБО-01-23", students_count: 24 },
    deadline_at: "2026-12-18T20:59:59Z",
    deadline_date: "2026-12-18",
    submission_format: "github",
    methodology: null,
    template: null,
    open_pool_visible: true,
    feedback_mode: "manual",
    requirements: [
      req("r1", "В репозитории есть README с инструкцией запуска"),
      req("r2", "Реализованы CRUD-эндпоинты для сущности «Заметка»"),
      req("r3", "Покрытие тестами не ниже 70 %"),
    ],
    questions: [
      {
        id: "q1",
        kind: "open",
        position: 1,
        text: "Почему для обновления заметки выбран PUT, а не PATCH?",
        options: null,
        correct_option: null,
        reference_answer: null,
      },
      {
        id: "q2",
        kind: "closed",
        position: 2,
        text: "Какой метод HTTP идемпотентен?",
        options: ["POST", "PUT", "CONNECT"],
        correct_option: 1,
        reference_answer: null,
      },
    ],
    scenarios: [],
    chat_id: "chat-1",
    locked_fields: [],
    updated_at: "2026-12-10T10:00:00Z",
    ...overrides,
  };
}

export function req(id: string, text: string): AssignmentDraft["requirements"][number] {
  return {
    id,
    position: 0,
    text,
    check_hint: null,
    sources: [],
    updated_by: "teacher",
    updated_at: "2026-12-10T10:00:00Z",
  };
}
