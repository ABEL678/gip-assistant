import type { CdeFilters } from "@/api/cdeApi"

/**
 * URL-состояние фильтров CDE-tracker (Спека cde-tracker: фильтр-бар и
 * URL-состояние). Единый формат для реестра и аналитики: ссылка с
 * `?filters` воспроизводит вид раздела у другого пользователя.
 */

export interface CdeFilterState {
  discipline: string
  section: string
  location: string
  complex: string
  marka: string
  status: string
  sheet_group: string
  category: string
  q: string
}

export const EMPTY_CDE_FILTERS: CdeFilterState = {
  discipline: "",
  section: "",
  location: "",
  complex: "",
  marka: "",
  status: "",
  sheet_group: "",
  category: "",
  q: "",
}

const FILTER_KEYS: (keyof CdeFilterState)[] = [
  "discipline",
  "section",
  "location",
  "complex",
  "marka",
  "status",
  "sheet_group",
  "category",
  "q",
]

/** Прочитать фильтры из query-строки URL. */
export function parseCdeFilters(search: URLSearchParams): CdeFilterState {
  const out: CdeFilterState = { ...EMPTY_CDE_FILTERS }
  for (const key of FILTER_KEYS) {
    out[key] = (search.get(key) ?? "").trim()
  }
  return out
}

/** Записать фильтры в query-строку (пустые значения не пишутся). */
export function cdeFiltersToSearchParams(
  filters: CdeFilterState,
): Record<string, string> {
  const out: Record<string, string> = {}
  for (const key of FILTER_KEYS) {
    const value = filters[key]?.trim()
    if (value) out[key] = value
  }
  return out
}

/** Фильтры UI (одиночные значения) → query-параметры API (массивы). */
export function cdeFiltersToApi(filters: CdeFilterState): CdeFilters {
  const api: CdeFilters = {}
  if (filters.discipline) api.discipline = [filters.discipline]
  if (filters.section) api.section = [filters.section]
  if (filters.location) api.location = [filters.location]
  if (filters.complex) api.complex = [filters.complex]
  if (filters.marka) api.marka = filters.marka
  if (filters.status) api.status = [filters.status]
  if (filters.sheet_group) api.sheet_group = [filters.sheet_group]
  if (filters.category) api.category = [filters.category]
  if (filters.q) api.q = filters.q
  return api
}

/** Каскад: смена верхнего уровня сбрасывает зависимые нижние. */
export function applyFilterChange(
  filters: CdeFilterState,
  key: keyof CdeFilterState,
  value: string,
): CdeFilterState {
  const next: CdeFilterState = { ...filters, [key]: value }
  if (key === "discipline") {
    next.section = ""
    next.location = ""
    next.complex = ""
    next.marka = ""
  } else if (key === "section") {
    next.location = ""
    next.complex = ""
    next.marka = ""
  } else if (key === "location") {
    next.complex = ""
    next.marka = ""
  } else if (key === "complex") {
    next.marka = ""
  }
  return next
}
