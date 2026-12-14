import type { AssignmentListParams, AssignmentStatus } from "../api/assignments";

/** Колонки таблицы экрана 1 → `sort` API (`docs/backend/prd.md` 5.2). */
export type SortKey = NonNullable<AssignmentListParams["sort"]>;
export type SortState = { key: SortKey; order: "asc" | "desc" } | null;

export type Filters = {
  status: AssignmentStatus | "";
  discipline_id: string;
  group_ids: string[];
};

export const EMPTY_FILTERS: Filters = { status: "", discipline_id: "", group_ids: [] };

/** Максимум строк за один запрос (ограничение API — 200). */
export const PAGE_SIZE = 200;

/** Число выбранных фильтров — бейдж на кнопке и `aria-label`. */
export function countFilters(f: Filters): number {
  return (f.status ? 1 : 0) + (f.discipline_id ? 1 : 0) + f.group_ids.length;
}

/** Состояние экрана → query-параметры списка. Пустые значения не передаются. */
export function toListParams(q: string, filters: Filters, sort: SortState): AssignmentListParams {
  const params: AssignmentListParams = {};
  const needle = q.trim();
  if (needle) params.q = needle;
  if (filters.status) params.status = filters.status;
  if (filters.discipline_id) params.discipline_id = filters.discipline_id;
  if (filters.group_ids.length) params.group_id = [...filters.group_ids].sort();
  if (sort) {
    params.sort = sort.key;
    params.order = sort.order;
  }
  return params;
}

/** Клик по заголовку: новый столбец — по возрастанию, повторный — по убыванию, затем снова по возрастанию. */
export function nextSort(current: SortState, key: SortKey): SortState {
  if (current?.key === key && current.order === "asc") return { key, order: "desc" };
  return { key, order: "asc" };
}
