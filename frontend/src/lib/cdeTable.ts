/**
 * CDE-tracker: реестр замечаний — сортировка серверная, виртуализация строк
 * клиентская (этап 4.4). Модуль без React, покрыт node-тестами.
 *
 * Список колонок `CdeCommentsTable` ↔ поля сортировки API
 * (`SORT_FIELDS` в `cde_query_service.py`): сортировать можно только по
 * серверным полям, иначе сервер молча сортирует по `id`.
 */

export type CdeSortOrder = "asc" | "desc"

/** Колонка таблицы, у которой есть серверная сортировка. */
export type CdeSortColumn =
  | "id"
  | "complex"
  | "status"
  | "author"
  | "created"
  | "category"

/** Колонка таблицы → поле сортировки API. `null` — сортировка не поддержана. */
export const CDE_SORTABLE: Record<string, CdeSortColumn | null> = {
  id: "id",
  complex: "complex",
  comment: null,
  author: "author",
  status: "status",
  sheet_group: null,
  created: "created",
  category: "category",
}

export interface CdeSortState {
  sort: string
  order: CdeSortOrder
}

/** Следующее состояние сортировки по клику на заголовок колонки.
 *
 * Цикл: новая колонка → asc, повторный клик → desc, ещё раз → сброс на `id asc`.
 */
export function nextCdeSort(
  current: CdeSortState,
  columnId: string,
): CdeSortState {
  const field = CDE_SORTABLE[columnId]
  if (!field) return current
  if (field === current.sort) {
    if (current.order === "asc") return { sort: field, order: "desc" }
    return { sort: "id", order: "asc" }
  }
  return { sort: field, order: "asc" }
}

/** Индикатор сортировки для заголовка колонки. */
export function sortIndicator(
  sort: string,
  order: CdeSortOrder,
  columnId: string,
): "" | "▲" | "▼" {
  const field = CDE_SORTABLE[columnId]
  if (!field || field !== sort) return ""
  return order === "asc" ? "▲" : "▼"
}

export interface VirtualWindow {
  start: number
  end: number
  top: number
  bottom: number
}

/** Видимое окно строк для фиксированной высоты строки и контейнера.
 *
 * Возвращает индексы [start, end) и высоты распорок сверху/снизу, чтобы
 * таблица оставалась обычной `<table>` и скроллилась в своём контейнере.
 */
export function virtualWindow(
  count: number,
  scrollTop: number,
  viewportHeight: number,
  rowHeight: number,
  overscan = 6,
): VirtualWindow {
  if (count <= 0) return { start: 0, end: 0, top: 0, bottom: 0 }
  const safeRow = Math.max(1, rowHeight)
  const safeView = Math.max(0, viewportHeight)
  const first = Math.floor(Math.max(0, scrollTop) / safeRow)
  const visible = Math.ceil(safeView / safeRow) + 1
  const start = Math.min(count, Math.max(0, first - overscan))
  const end = Math.min(count, Math.max(start, first + visible + overscan))
  return {
    start,
    end,
    top: start * safeRow,
    bottom: Math.max(0, (count - end) * safeRow),
  }
}

/** Высота контейнера по умолчанию (px): ~12 строк при 48px. */
export const CDE_ROW_HEIGHT = 48
export const CDE_VIEWPORT_HEIGHT = 576
